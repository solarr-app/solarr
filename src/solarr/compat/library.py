"""Sonarr/Radarr library resources, translated from already-loaded native state.

Phase 2 slice 2.3, implementing ADR-0026. Everything here is translation: each
function takes native values a caller has already read and returns the mapping
upstream would have serialized. Nothing queries, scores, or writes, and no read
allocates a compatibility id (ADR-0025 Decision 4) — the ids arrive as arguments
because the projection is a stored fact, never a computation.

Two rules from ADR-0026 shape every mapping below.

**The key set is upstream's** (Decision 3). Every key the slice 2.0 capture
recorded is answered, and where Solarr has nothing to say the value is a
truthful empty one: ``""`` for text, ``[]`` for a collection, ``0``/``false``
for a number or flag, ``{}`` for a container of records we have none of, and
upstream's own zero-shaped object where it nests a record that is always
present. An empty value is never a claim: ``"overview": ""`` says Solarr has no
synopsis, not that the series has none.

**Presentation metadata stays absent** (Decision 2). No runtime, rating,
poster URL, certification, or genre is invented here. Those arrive with a
metadata provider or they do not arrive.

The recorded bodies in ``tests/fixtures/compat_scope/`` are the specification
for the ``series``, ``episode``, ``movie`` and ``rootfolder`` key sets. Three
nested elements have no recorded example — the captured library has no files at
all, and its one captured series has no alternate titles — so the embedded
``episodeFile`` and ``movieFile`` objects and a Sonarr ``alternateTitles``
element take their key sets from the pinned upstream OpenAPI documents in
``tests/fixtures/compat_scope/openapi/`` instead. That is one convention for
all three, and ``tests/test_compat_reads.py`` asserts each key set against the
document it claims to come from, so a re-pin cannot drift them silently.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import PurePosixPath

from solarr.media import (
    EpisodeRecord,
    MinimumAvailability,
    MovieRecord,
    SceneNumber,
    SeriesNumbering,
    TvRecord,
)
from solarr.media.movie import DEFAULT_MINIMUM_AVAILABILITY
from solarr_parser import InterpretationShape, Revision

from .naming import clean_title, movie_slug, series_slug, sort_title

__all__ = [
    "UNPROJECTED",
    "ItemState",
    "Placement",
    "PresentFile",
    "episode_file_payload",
    "episode_payload",
    "movie_file_payload",
    "movie_payload",
    "relative_to",
    "root_folder_payload",
    "series_payload",
]

# Sonarr keeps exactly one language profile, the deprecated one slice 2.2
# already answers from `reads.py`; every series points at it.
_DEPRECATED_LANGUAGE_PROFILE_ID = 1

# Upstream's sentinel for "this record has no such id" — the same 0 it answers
# for `movieFileId` and `episodeFileId` when no file is present.
UNPROJECTED = 0

# Upstream's own row for a quality it cannot name: both surfaces' tables begin
# with it, so it is what a file whose definition this surface has no row for is
# answered with rather than a shape invented for the occasion.
UNKNOWN_QUALITY: Mapping[str, object] = {
    "id": 0,
    "name": "Unknown",
    "source": "unknown",
    "resolution": 0,
}

# What upstream calls each of the numbering shapes a TV record can prefer.
# Solarr's shapes and upstream's `seriesType` are not the same vocabulary: an
# absolute-numbered series is what upstream means by "anime" and a dated one is
# its "daily", and everything else is "standard". The capture pins only the
# standard case (Breaking Bad), so the other two are read off upstream's
# documented meaning rather than off recorded traffic.
_SERIES_TYPES: Mapping[InterpretationShape, str] = {
    InterpretationShape.ABSOLUTE_EPISODE: "anime",
    InterpretationShape.DATED_EPISODE: "daily",
}
_DEFAULT_SERIES_TYPE = "standard"
_SERIES_NUMBERINGS: Mapping[str, SeriesNumbering] = {
    "standard": SeriesNumbering.STANDARD,
    "daily": SeriesNumbering.DAILY,
    "anime": SeriesNumbering.ANIME,
}


@dataclass(frozen=True, slots=True)
class PresentFile:
    """The file present for one item, with the ids the surfaces address it by.

    ``quality`` is the addressed surface's own quality object for the file, taken
    verbatim from the generated table (ADR-0028 Decision 2) — upstream numbers
    qualities in a static enum, so its id is not one this host allocates. A file
    whose definition the surface has no row for keeps upstream's own unknown
    quality rather than a plausible neighbour.
    """

    remote_id: int = UNPROJECTED
    path: str = ""
    relative_path: str = ""
    size: int = 0
    release_group: str = ""
    release_title: str = ""
    quality: Mapping[str, object] = field(default_factory=lambda: UNKNOWN_QUALITY)
    revision: Revision = field(default_factory=Revision)
    #: Upstream's ``MediaInfoResource`` (ADR-0070); empty where the file was
    #: never analysed, as ADR-0026 Decision 3 answers an unknown object.
    media_info: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ItemState:
    """One media item as a surface sees it: its id, its flag, and its file.

    ``remote_id`` is ``0`` for an item the addressed surface does not number —
    a movie's edition items, which upstream has no concept for (ADR-0025
    Decision 3).
    """

    remote_id: int = UNPROJECTED
    monitored: bool = False
    file: PresentFile | None = None


@dataclass(frozen=True, slots=True)
class Placement:
    """Where one target sits on disk and how the host treats it.

    Every field is host-owned native state (ADR-0026 Decision 1) rather than
    anything a metadata provider would fill. ``quality_profile_id`` is the
    target's effective profile through the surface's ``qualityprofile``
    projection, and ``0`` while that profile has none.
    """

    path: str = ""
    root_folder_path: str = ""
    monitored: bool = False
    # Timezone-aware UTC. None is "we were never told when", which the answer
    # spells as the empty string rather than as the epoch.
    added: datetime | None = None
    quality_profile_id: int = UNPROJECTED
    #: Sonarr's ``monitorNewItems``: monitor seasons a refresh discovers.
    monitor_new_items: bool = True


@dataclass(frozen=True, slots=True)
class _Counted:
    """The raw counts one season's or one library target's items produce."""

    total: int = 0
    with_files: int = 0
    available: int = 0
    size: int = 0
    release_groups: tuple[str, ...] = field(default_factory=tuple)


def _stamp(value: datetime | None) -> str:
    """One instant in the shape every recorded body carries, or ``""``.

    Not ``timestamps.format_instant`` under another name, though the two agree on
    every aware-UTC value: this one formats the clock it is handed, so a value
    carrying another offset — or none — is rendered as-is with a ``Z`` on it,
    where the native one converts first. Both callers here read from
    ``TargetDetails.added``, which the store always loads as aware UTC, and
    this module is a pure mapper that must not depend on the native adapter.
    """

    if value is None:
        return ""
    return (
        f"{value.year:04d}-{value.month:02d}-{value.day:02d}"
        f"T{value.hour:02d}:{value.minute:02d}:{value.second:02d}Z"
    )


def _day(value: date | None) -> str:
    return "" if value is None else value.isoformat()


def _midnight(value: date | None) -> str:
    """A date as upstream spells ``firstAired``/``lastAired``: midnight UTC."""

    return "" if value is None else f"{value.isoformat()}T00:00:00Z"


def _size_on_disk(files: Iterable[PresentFile]) -> int:
    """The bytes ``files`` take, each path counted once.

    A multi-episode file is recorded for every episode it covers, under one
    path; upstream holds it as one episode file and sums its size once.
    """

    by_path: dict[str, int] = {}
    unnamed = 0
    for file in files:
        if file.path:
            by_path[file.path] = file.size
        else:
            unnamed += file.size
    return sum(by_path.values()) + unnamed


def _count(states: Iterable[ItemState], *, available: Iterable[bool]) -> _Counted:
    total = 0
    with_files = 0
    counted_available = 0
    present_files: list[PresentFile] = []
    groups: set[str] = set()
    for state, is_available in zip(states, available, strict=True):
        total += 1
        if is_available:
            counted_available += 1
        present = state.file
        if present is None:
            continue
        with_files += 1
        present_files.append(present)
        if present.release_group:
            groups.add(present.release_group)
    return _Counted(
        total,
        with_files,
        counted_available,
        _size_on_disk(present_files),
        tuple(sorted(groups)),
    )


def _percent(counted: _Counted) -> float | int:
    """Upstream's ``percentOfEpisodes``: files over available episodes.

    Only the zero case is pinned by the capture, where it is the integer ``0``
    rather than ``0.0`` — nothing recorded exercises a library with files, so
    how upstream renders a fractional percentage is not something this can
    claim to reproduce.
    """

    if counted.available == 0:
        return 0
    return counted.with_files / counted.available * 100


def _statistics(counted: _Counted) -> dict[str, object]:
    return {
        "episodeFileCount": counted.with_files,
        "episodeCount": counted.available,
        "totalEpisodeCount": counted.total,
        "sizeOnDisk": counted.size,
        "releaseGroups": list(counted.release_groups),
        "percentOfEpisodes": _percent(counted),
    }


def _is_available(episode: EpisodeRecord, state: ItemState, today: date) -> bool:
    """Whether upstream would count this episode in ``episodeCount``.

    Upstream's own rule: an episode counts once it is wanted and has aired, or
    once a file exists for it regardless. The capture pins only the falsy side
    — every recorded episode is unmonitored and fileless, so the recorded
    ``episodeCount`` is 0 for every season — which the aired half of the rule
    cannot be distinguished by. An episode with no air date has not aired.
    """

    if state.file is not None:
        return True
    return state.monitored and episode.air_date is not None and episode.air_date <= today


def _seasons(
    record: TvRecord, items: Mapping[str, ItemState], today: date
) -> tuple[list[dict[str, object]], _Counted]:
    """Every season the target's episodes describe, plus the whole-series roll-up.

    Season 0 is a real season here because it is one in the recorded answer:
    the capture's Breaking Bad carries a season 0 of 18 specials, counted in
    both the season's and the series' ``totalEpisodeCount``. Only
    ``seasonCount`` leaves it out, which is upstream's own asymmetry.
    """

    ordered: dict[int, list[EpisodeRecord]] = {}
    for episode in record.episodes:
        ordered.setdefault(episode.season, []).append(episode)

    rows: list[dict[str, object]] = []
    every: list[EpisodeRecord] = []
    for season in sorted(ordered):
        episodes = ordered[season]
        every.extend(episodes)
        states = [items.get(episode.item.key, ItemState()) for episode in episodes]
        counted = _count(
            states,
            available=(
                _is_available(episode, state, today)
                for episode, state in zip(episodes, states, strict=True)
            ),
        )
        rows.append(
            {
                "seasonNumber": season,
                # Solarr monitors items, not seasons, so a season is monitored
                # when the host wants a better file for any episode of it.
                "monitored": any(state.monitored for state in states),
                "statistics": _statistics(counted),
            }
        )

    states = [items.get(episode.item.key, ItemState()) for episode in every]
    total = _count(
        states,
        available=(
            _is_available(episode, state, today)
            for episode, state in zip(every, states, strict=True)
        ),
    )
    return rows, total


def _aired(record: TvRecord) -> tuple[date | None, date | None]:
    """The first and last air dates of the target's non-special episodes.

    Specials are excluded because the recorded answer excludes them: Breaking
    Bad's ``lastAired`` is 2013-09-29, the last season-5 episode, while its
    season 0 carries a 2020-02-16 special.
    """

    dates = sorted(
        episode.air_date
        for episode in record.episodes
        if episode.season > 0 and episode.air_date is not None
    )
    return (dates[0], dates[-1]) if dates else (None, None)


def _alternate_titles(record: TvRecord) -> list[dict[str, object]]:
    """A series' stored aliases in upstream's shape.

    The captured series has none, so the recorded value is ``[]`` and no
    recorded element pins this shape. The key set therefore comes from
    ``AlternateTitleResource`` in the pinned
    ``tests/fixtures/compat_scope/openapi/sonarr-v3.json``, the same rule the
    embedded file objects follow, and the values follow ADR-0026 Decision 3:
    Solarr stores the title, the season it applies to, with ``-1`` meaning
    "any season", and the scene season its releases use where that differs, and the scene-mapping keys it has nothing for are answered
    empty rather than fabricated or dropped.
    """

    return [
        {
            "title": alias.title,
            "seasonNumber": -1 if alias.season is None else alias.season,
            "sceneSeasonNumber": alias.scene_season or 0,
            "sceneOrigin": "",
            "comment": "",
        }
        for alias in record.aliases
    ]


def root_folder_payload(
    *, remote_id: int, path: str, accessible: bool, free_space: int
) -> dict[str, object]:
    """One ``rootfolder`` row.

    ``accessible`` and ``freeSpace`` are statements about *this* host, measured
    by the caller, not the numbers the capture recorded from the machine it was
    taken on. ``unmappedFolders`` is empty because Solarr never scans a root
    folder for content it does not know about; the capture's own answer was
    empty too, so the shape of a non-empty entry is not something this can
    claim to know.
    """

    return {
        "path": path,
        "accessible": accessible,
        "freeSpace": free_space,
        "unmappedFolders": [],
        "id": remote_id,
    }


def series_payload(
    record: TvRecord,
    *,
    remote_id: int,
    placement: Placement,
    items: Mapping[str, ItemState],
    today: date,
    tags: Sequence[int] = (),
) -> dict[str, object]:
    """One Sonarr ``series`` row, in the recorded key order.

    ``year`` is derived from the first air date rather than stored: Solarr's TV
    record has no year of its own, and upstream's is the year the series began.
    ``seasonFolder`` is ``true`` because Solarr's TV import layout always writes
    a ``Season NN`` directory — a fact about this application, not a guess.
    ``useSceneNumbering`` is ``true`` once a person has entered scene numbering
    for any episode, which is when upstream matches by it.
    """

    first_aired, last_aired = _aired(record)
    seasons, total = _seasons(record, items, today)
    return {
        "title": record.title,
        "alternateTitles": _alternate_titles(record),
        "sortTitle": sort_title(record.title),
        "status": "",
        "ended": False,
        "overview": "",
        "network": "",
        "airTime": "",
        "images": [],
        "originalLanguage": {"id": 0, "name": ""},
        "seasons": seasons,
        "year": 0 if first_aired is None else first_aired.year,
        "path": placement.path,
        "qualityProfileId": placement.quality_profile_id,
        "seasonFolder": True,
        "monitored": placement.monitored,
        "monitorNewItems": "all" if placement.monitor_new_items else "none",
        "useSceneNumbering": bool(record.scene_numbers),
        "runtime": 0,
        "tvdbId": record.tvdb_id or 0,
        "tvRageId": 0,
        "tvMazeId": 0,
        "tmdbId": record.tmdb_id or 0,
        "firstAired": _midnight(first_aired),
        "lastAired": _midnight(last_aired),
        "seriesType": _series_type(record),
        "cleanTitle": clean_title(record.title),
        "imdbId": record.imdb_id or "",
        "titleSlug": series_slug(record.title),
        "rootFolderPath": placement.root_folder_path,
        "certification": "",
        "genres": [],
        "tags": list(tags),
        "added": _stamp(placement.added),
        "ratings": {"votes": 0, "value": 0},
        "statistics": {"seasonCount": _season_count(record), **_statistics(total)},
        "languageProfileId": _DEPRECATED_LANGUAGE_PROFILE_ID,
        "id": remote_id,
    }


def _season_count(record: TvRecord) -> int:
    """Seasons excluding specials — upstream counts season 0 out of this one."""

    return len({episode.season for episode in record.episodes if episode.season > 0})


def _series_type(record: TvRecord) -> str:
    shape = record.preferred_shape
    if shape is None:
        return _DEFAULT_SERIES_TYPE
    return _SERIES_TYPES.get(shape, _DEFAULT_SERIES_TYPE)


def parse_series_type(value: object) -> SeriesNumbering | None:
    """A Sonarr ``seriesType`` value, or ``None`` for one it does not name."""

    if isinstance(value, str):
        return _SERIES_NUMBERINGS.get(value.strip().lower())
    # Upstream's enum converter reads its numbers too: 0, 1 and 2 in this order.
    if isinstance(value, int) and not isinstance(value, bool):
        return dict(enumerate(_SERIES_NUMBERINGS.values())).get(value)
    return None


def episode_payload(
    record: EpisodeRecord,
    *,
    series_id: int,
    season_number: int,
    state: ItemState,
    include_file: bool = False,
    scene: SceneNumber | None = None,
) -> dict[str, object]:
    """One Sonarr ``episode`` row, optionally with its file embedded.

    ``absoluteEpisodeNumber`` is present only when the episode has exactly one
    absolute number, which is upstream's own conditional: the recorded body
    omits the key entirely for the 18 episodes that have no absolute number.
    ``finaleType`` is omitted for the same reason and always — it is metadata
    Solarr does not store, and upstream omits it when it has none either.
    """

    present = state.file
    payload: dict[str, object] = {
        "seriesId": series_id,
        "tvdbId": 0,
        "episodeFileId": UNPROJECTED if present is None else present.remote_id,
        "seasonNumber": season_number,
        "episodeNumber": record.number,
        "title": "",
        "airDate": _day(record.air_date),
        "airDateUtc": "",
        "runtime": 0,
        "overview": "",
        "hasFile": present is not None,
        "monitored": state.monitored,
    }
    if len(record.absolute_numbers) == 1:
        payload["absoluteEpisodeNumber"] = record.absolute_numbers[0]
    # The scene numbers a person entered; upstream omits a null one.
    if scene is not None:
        for key, value in (
            ("sceneAbsoluteEpisodeNumber", scene.absolute),
            ("sceneEpisodeNumber", scene.number),
            ("sceneSeasonNumber", scene.season),
        ):
            if value is not None:
                payload[key] = value
    payload["unverifiedSceneNumbering"] = False if scene is None else scene.unverified
    payload["id"] = state.remote_id
    if include_file and present is not None:
        payload["episodeFile"] = episode_file_payload(
            present, series_id=series_id, season_number=season_number
        )
    return payload


#: Radarr's ``MovieStatusType`` spellings for each stored stage (ADR-0060).
_RADARR_AVAILABILITY = {
    MinimumAvailability.ANNOUNCED: "announced",
    MinimumAvailability.IN_CINEMAS: "inCinemas",
    MinimumAvailability.RELEASED: "released",
}

#: What Radarr accepts on a write: its JSON names, case-insensitively, or the
#: enum's numbers. ``tba`` gates exactly as ``announced`` does, and 4 is the
#: retired ``preDB``, which current Radarr treats as ``released``.
_RADARR_STAGES: dict[str | int, MinimumAvailability] = {
    "tba": MinimumAvailability.ANNOUNCED,
    "announced": MinimumAvailability.ANNOUNCED,
    "incinemas": MinimumAvailability.IN_CINEMAS,
    "released": MinimumAvailability.RELEASED,
    "predb": MinimumAvailability.RELEASED,
    0: MinimumAvailability.ANNOUNCED,
    1: MinimumAvailability.ANNOUNCED,
    2: MinimumAvailability.IN_CINEMAS,
    3: MinimumAvailability.RELEASED,
    4: MinimumAvailability.RELEASED,
}


def radarr_minimum_availability(value: MinimumAvailability | None) -> str:
    return _RADARR_AVAILABILITY[value or DEFAULT_MINIMUM_AVAILABILITY]


def parse_radarr_minimum_availability(value: object) -> MinimumAvailability | None:
    """A Radarr ``minimumAvailability`` value, or ``None`` for one it does not name."""

    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        return _RADARR_STAGES.get(value.strip().lower())
    if isinstance(value, int):
        return _RADARR_STAGES.get(value)
    return None


def movie_payload(
    record: MovieRecord,
    *,
    remote_id: int,
    placement: Placement,
    items: Sequence[ItemState],
    available: bool,
    tags: Sequence[int] = (),
) -> dict[str, object]:
    """One Radarr ``movie`` row, in the recorded key order.

    ``available`` is the caller's ``isAvailable`` verdict (ADR-0060), which
    reads the stored metadata this row does not carry.

    A work appears exactly once however many edition items it expands to
    (ADR-0025 Decision 3), and its file state is the union over those items:
    ``hasFile`` is true when any of them has a file, ``sizeOnDisk`` is their
    total, and ``statistics.movieFileCount`` counts all of them.

    Upstream has room for one file per movie, so a multi-edition work with more
    than one present file has to nominate one. ``items`` arrives ordered by the
    caller with the default edition first, and the nominee is the first present
    file in that order — the default edition's when it has one, and otherwise
    the first edition that does. ``movieFileId`` and the embedded ``movieFile``
    are both that one file, so the two can never name different files, and the
    editions upstream cannot see stay invisible.
    """

    present = [state.file for state in items if state.file is not None]
    nominee = present[0] if present else None
    groups = sorted({file.release_group for file in present if file.release_group})
    size = _size_on_disk(present)
    payload: dict[str, object] = {
        "title": record.title,
        "originalTitle": "",
        "originalLanguage": {"id": 0, "name": ""},
        "alternateTitles": [],
        "secondaryYearSourceId": 0,
        "sortTitle": sort_title(record.title),
        "sizeOnDisk": size,
        "status": "",
        "overview": "",
        "inCinemas": "",
        "physicalRelease": "",
        "digitalRelease": "",
        "releaseDate": "",
        "images": [],
        "website": "",
        "year": record.year or 0,
        "youTubeTrailerId": "",
        "studio": "",
        "path": placement.path,
        "qualityProfileId": placement.quality_profile_id,
        "hasFile": bool(present),
        "movieFileId": UNPROJECTED if nominee is None else nominee.remote_id,
        "monitored": placement.monitored,
        "minimumAvailability": radarr_minimum_availability(record.minimum_availability),
        # Without the provider's dates; the read that has them restates it.
        "isAvailable": available,
        # Upstream's `folderName` is the movie's own directory, which is what
        # `path` already is; the recorded answer carries the same string twice.
        "folderName": placement.path,
        "runtime": 0,
        "cleanTitle": clean_title(record.title),
        "imdbId": record.imdb_id or "",
        "tmdbId": record.tmdb_id or 0,
        "titleSlug": movie_slug(record.tmdb_id),
        "rootFolderPath": placement.root_folder_path,
        "certification": "",
        "genres": [],
        "keywords": [],
        "tags": list(tags),
        "added": _stamp(placement.added),
        # Radarr nests a map of rating sources rather than one rating record,
        # so the truthful empty value is an empty map rather than a zeroed one.
        "ratings": {},
        "collection": {},
        "popularity": 0,
        "statistics": {
            "movieFileCount": len(present),
            "sizeOnDisk": size,
            "releaseGroups": groups,
        },
        "id": remote_id,
    }
    if nominee is not None:
        payload["movieFile"] = movie_file_payload(nominee, movie_id=remote_id)
    return payload


def episode_file_payload(
    present: PresentFile, *, series_id: int, season_number: int
) -> dict[str, object]:
    """The ``episodeFile`` object ``includeEpisodeFile=true`` embeds.

    Nothing in the capture recorded one: the captured library has no files at
    all, so ``hasFile`` is false everywhere in it. The key set therefore comes
    from ``EpisodeFileResource`` in the pinned upstream document
    ``tests/fixtures/compat_scope/openapi/sonarr-v3.json``, and the empty values
    follow ADR-0026 Decision 3 the same way the recorded resources do.
    ``qualityCutoffNotMet`` is ``false`` rather than computed: whether the
    profile's cutoff is met is a decision the upgrade loop owns, and answering
    it here would put scoring on a read path.
    """

    return {
        "seriesId": series_id,
        "seasonNumber": season_number,
        "dateAdded": "",
        "relativePath": present.relative_path,
        "path": present.path,
        "size": present.size,
        "sceneName": present.release_title,
        "releaseGroup": present.release_group,
        "languages": [],
        "quality": {
            "quality": dict(present.quality),
            "revision": {
                "version": present.revision.version,
                "real": present.revision.real,
                "isRepack": present.revision.is_repack,
            },
        },
        "customFormats": [],
        "customFormatScore": 0,
        "indexerFlags": 0,
        "mediaInfo": dict(present.media_info),
        "qualityCutoffNotMet": False,
        "releaseType": "",
        "id": present.remote_id,
    }


def movie_file_payload(present: PresentFile, *, movie_id: int) -> dict[str, object]:
    """The ``movieFile`` object a movie with a file embeds.

    Radarr carries this object on ``MovieResource`` itself rather than behind a
    query parameter, so a movie with a file always embeds it and a movie with
    none omits the key entirely. Bazarr reads ``movieFile.path`` to find the
    video it will write a subtitle next to, so omitting it from a movie that
    has a file is the failure mode ADR-0026 Decision 3 exists to prevent.

    Nothing in the capture recorded one — the captured library has no files at
    all — so the key set comes from ``MovieFileResource`` in the pinned upstream
    document ``tests/fixtures/compat_scope/openapi/radarr-v3.json``, exactly as
    ``episode_file_payload`` takes its own from Sonarr's, and the empty values
    follow ADR-0026 Decision 3 the same way the recorded resources do.

    Two keys are empty for reasons of their own. ``edition`` is upstream's free
    text for the cut a release carries, and Solarr's edition items are a native
    concept Radarr cannot see (ADR-0025 Decision 3) — answering their key here
    would leak the thing the surface hides and claim upstream's vocabulary for
    a slug that is not it. ``qualityCutoffNotMet`` is ``false`` rather than
    computed, for the same reason it is on the Sonarr side: whether the
    profile's cutoff is met is the upgrade loop's decision, and answering it
    here would put scoring on a read path.
    """

    return {
        "movieId": movie_id,
        "dateAdded": "",
        "relativePath": present.relative_path,
        "path": present.path,
        "size": present.size,
        "sceneName": present.release_title,
        "releaseGroup": present.release_group,
        "edition": "",
        "languages": [],
        "quality": {
            "quality": dict(present.quality),
            "revision": {
                "version": present.revision.version,
                "real": present.revision.real,
                "isRepack": present.revision.is_repack,
            },
        },
        "customFormats": [],
        "customFormatScore": 0,
        "indexerFlags": 0,
        "mediaInfo": dict(present.media_info),
        "originalFilePath": "",
        "qualityCutoffNotMet": False,
        "id": present.remote_id,
    }


def relative_to(path: str, root: str) -> str:
    """A file's path as upstream's ``relativePath``: relative to its target.

    A file that does not sit under the target's own directory keeps its file
    name, which is the most upstream's key can honestly carry for it.
    """

    if root:
        if (
            "//" not in path
            and "//" not in root
            and "/." not in path
            and "/." not in root
            and not path.startswith(".")
            and not root.startswith(".")
        ):
            stripped_root = root.rstrip("/")
            stripped_path = path.rstrip("/")
            if not stripped_root:
                if stripped_path.startswith("/"):
                    return stripped_path[1:] or "."
            elif stripped_path == stripped_root:
                return "."
            elif stripped_path.startswith(f"{stripped_root}/"):
                return stripped_path[len(stripped_root) + 1 :]
            else:
                _, _, tail = stripped_path.rpartition("/")
                return tail
        candidate = PurePosixPath(path)
        try:
            return str(candidate.relative_to(PurePosixPath(root)))
        except ValueError:
            pass
    if "//" not in path and "/." not in path and not path.startswith("."):
        _, _, tail = path.rstrip("/").rpartition("/")
        return tail
    return PurePosixPath(path).name
