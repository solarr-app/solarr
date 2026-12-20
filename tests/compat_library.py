"""The library the slice 2.0 capture recorded, in upstream's vocabulary.

Phase 2 slice 2.3. The slice 2.3 contract test seeds a Solarr library
equivalent to the one ``docs/compat-scope-capture.md`` recorded, so the replay
in ``tests/compat_replay.py`` has something to diff against
(``docs/adr/0026-compat-library-read-projection.md`` Decision 5). Hand-copying
that seed would let it drift from the fixtures the replay actually uses; this
module extracts it from the recorded response bodies instead, so a change to
the fixtures breaks the seed loudly rather than leaving it stale.

The shapes below are upstream's — Sonarr's and Radarr's ``series``/``episode``/
``movie``/``rootfolder`` resources — not Solarr's native model, which other
Phase 2 stories are still building out. Extraction is strict: a missing key or
one with an unexpected type raises immediately, naming the fixture and the key,
because a silent default here would let the seed quietly stop matching what was
actually recorded.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, cast

from .compat_replay import Exchange, load

# The scenario each capture lives in, matched by (surface, method, path).
_OVERSEERR_LIBRARY = "overseerr_library"
_BAZARR_CONNECT = "bazarr_connect"
_RECYCLARR_SYNC = "recyclarr_sync"


class MalformedFixture(ValueError):
    """A recorded fixture no longer has the shape this seed depends on."""


@dataclass(frozen=True, slots=True)
class CapturedSeason:
    """One entry of a series' recorded ``seasons`` array."""

    season_number: int
    episode_count: int


@dataclass(frozen=True, slots=True)
class CapturedSeries:
    """The one TV series ``overseerr_library`` recorded: Breaking Bad."""

    title: str
    sort_title: str
    clean_title: str
    year: int
    tvdb_id: int
    tmdb_id: int
    imdb_id: str
    title_slug: str
    path: str
    root_folder_path: str
    quality_profile_id: int
    monitored: bool
    added: str
    seasons: tuple[CapturedSeason, ...]
    episode_count: int
    id: int


@dataclass(frozen=True, slots=True)
class CapturedEpisode:
    """One row of ``bazarr_connect``'s recorded ``GET /api/v3/episode``.

    The fixture body carries ``seriesId``, not the series title, so callers
    resolve it against the ``CapturedSeries`` extracted from the same library
    (see ``extract_episodes``).
    """

    series_title: str
    season_number: int
    episode_number: int
    tvdb_id: int
    title: str
    air_date: str
    air_date_utc: str
    runtime: int
    monitored: bool
    id: int
    # Upstream omits the key entirely for an episode that has no absolute
    # number — the recorded body carries it for the 62 regular episodes and
    # not for the 18 specials — so absence is a recorded fact, not a gap.
    absolute_episode_number: int | None


@dataclass(frozen=True, slots=True)
class CapturedMovie:
    """One row of ``bazarr_connect``'s recorded ``GET /api/v3/movie``.

    ``bazarr_connect`` records two movies where ``overseerr_library`` records
    only the one Overseerr requested; the richer, two-movie answer is the one
    that exercises a seed with more than a single row, so it is preferred here.
    """

    title: str
    original_title: str
    year: int
    tmdb_id: int
    imdb_id: str
    title_slug: str
    path: str
    folder_name: str
    root_folder_path: str
    quality_profile_id: int
    monitored: bool
    minimum_availability: str
    added: str
    id: int


@dataclass(frozen=True, slots=True)
class CapturedRootFolder:
    """One recorded ``GET /api/v3/rootfolder`` row, per surface."""

    surface: str
    path: str
    id: int


@dataclass(frozen=True, slots=True)
class CapturedProfile:
    """One recorded ``GET /api/v3/qualityprofile`` row, in upstream's vocabulary.

    ``groups`` holds only what the profile *allows*, worst rank first, spelling
    each quality by the name upstream gave it — a quality group collapses to the
    tuple of names inside it, because grouping is exactly what a native quality
    group means. What the profile disallows is absent rather than ranked last,
    which is the same distinction ``QualityProfile.groups`` draws.
    """

    name: str
    upgrade_allowed: bool
    cutoff: int
    # The quality the recorded ``cutoff`` id names, resolved inside the same
    # recorded document — a group cutoff resolves to the first quality in it.
    # The id itself is upstream's numbering and means nothing to Solarr; the name
    # is what a native definition can be found for.
    cutoff_quality: str
    groups: tuple[tuple[str, ...], ...]
    id: int


def _object(value: object, fixture: str, key: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise MalformedFixture(
            f"{fixture}: expected an object at {key!r}, got {type(value).__name__}"
        )
    return cast("dict[str, Any]", value)


def _array(value: object, fixture: str, key: str) -> list[Any]:
    if not isinstance(value, list):
        raise MalformedFixture(
            f"{fixture}: expected an array at {key!r}, got {type(value).__name__}"
        )
    return cast("list[Any]", value)


def _field(source: Mapping[str, Any], key: str, kind: type, fixture: str) -> Any:
    """Pull ``key`` out of ``source``, strictly. Missing or mistyped both raise."""

    if key not in source:
        raise MalformedFixture(f"{fixture}: missing key {key!r}")
    value = source[key]
    # bool is a subclass of int; ask for the exact kind that was requested so
    # a monitored flag can never pass as a quality profile id.
    if kind is int and isinstance(value, bool):
        raise MalformedFixture(f"{fixture}: key {key!r} has unexpected type bool, expected int")
    if not isinstance(value, kind):
        raise MalformedFixture(
            f"{fixture}: key {key!r} has unexpected type "
            f"{type(value).__name__}, expected {kind.__name__}"
        )
    return value


def _str(source: Mapping[str, Any], key: str, fixture: str) -> str:
    return str(_field(source, key, str, fixture))


def _int(source: Mapping[str, Any], key: str, fixture: str) -> int:
    return int(_field(source, key, int, fixture))


def _bool(source: Mapping[str, Any], key: str, fixture: str) -> bool:
    return bool(_field(source, key, bool, fixture))


def _optional_int(source: Mapping[str, Any], key: str, fixture: str) -> int | None:
    """A key upstream itself omits when it has nothing to put there.

    Absence stays absence rather than becoming a zero: the seed has to be able
    to reproduce which episodes carry the key and which do not.
    """

    return None if key not in source else _int(source, key, fixture)


def _nested_object(source: Mapping[str, Any], key: str, fixture: str) -> dict[str, Any]:
    if key not in source:
        raise MalformedFixture(f"{fixture}: missing key {key!r}")
    return _object(source[key], fixture, key)


def _nested_array(source: Mapping[str, Any], key: str, fixture: str) -> list[Any]:
    if key not in source:
        raise MalformedFixture(f"{fixture}: missing key {key!r}")
    return _array(source[key], fixture, key)


def _find(exchanges: Sequence[Exchange], surface: str, method: str, path: str) -> Exchange:
    for exchange in exchanges:
        if exchange.surface == surface and exchange.method == method and exchange.path == path:
            return exchange
    raise MalformedFixture(f"no recorded {surface} {method} {path} exchange")


def extract_series() -> tuple[CapturedSeries, ...]:
    """Every TV series ``overseerr_library`` recorded from ``GET /series``."""

    fixture = _OVERSEERR_LIBRARY
    exchange = _find(load([fixture]), "sonarr", "GET", "/api/v3/series")
    body = _array(exchange.response_body, fixture, "$")

    series: list[CapturedSeries] = []
    for entry in body:
        row = _object(entry, fixture, "$[series]")
        statistics = _nested_object(row, "statistics", fixture)
        seasons_raw = _nested_array(row, "seasons", fixture)
        seasons: list[CapturedSeason] = []
        for season_entry in seasons_raw:
            season = _object(season_entry, fixture, "seasons[]")
            season_statistics = _nested_object(season, "statistics", fixture)
            seasons.append(
                CapturedSeason(
                    season_number=_int(season, "seasonNumber", fixture),
                    episode_count=_int(season_statistics, "totalEpisodeCount", fixture),
                )
            )
        series.append(
            CapturedSeries(
                title=_str(row, "title", fixture),
                sort_title=_str(row, "sortTitle", fixture),
                clean_title=_str(row, "cleanTitle", fixture),
                year=_int(row, "year", fixture),
                tvdb_id=_int(row, "tvdbId", fixture),
                tmdb_id=_int(row, "tmdbId", fixture),
                imdb_id=_str(row, "imdbId", fixture),
                title_slug=_str(row, "titleSlug", fixture),
                path=_str(row, "path", fixture),
                root_folder_path=_str(row, "rootFolderPath", fixture),
                quality_profile_id=_int(row, "qualityProfileId", fixture),
                monitored=_bool(row, "monitored", fixture),
                added=_str(row, "added", fixture),
                seasons=tuple(seasons),
                episode_count=_int(statistics, "totalEpisodeCount", fixture),
                id=_int(row, "id", fixture),
            )
        )
    return tuple(series)


def extract_episodes(series: Sequence[CapturedSeries]) -> tuple[CapturedEpisode, ...]:
    """Every episode ``bazarr_connect`` recorded from ``GET /episode``.

    Each row is stamped with a ``seriesId``, resolved here against ``series``
    (normally the result of ``extract_series()``) so ``CapturedEpisode`` can
    carry the series title Bazarr itself never asks for by id alone.
    """

    fixture = _BAZARR_CONNECT
    exchange = _find(load([fixture]), "sonarr", "GET", "/api/v3/episode")
    body = _array(exchange.response_body, fixture, "$")

    titles_by_id = {captured.id: captured.title for captured in series}

    episodes: list[CapturedEpisode] = []
    for entry in body:
        row = _object(entry, fixture, "$[episode]")
        series_id = _int(row, "seriesId", fixture)
        if series_id not in titles_by_id:
            raise MalformedFixture(
                f"{fixture}: episode references seriesId {series_id}, "
                "which is not among the extracted series"
            )
        episodes.append(
            CapturedEpisode(
                series_title=titles_by_id[series_id],
                season_number=_int(row, "seasonNumber", fixture),
                episode_number=_int(row, "episodeNumber", fixture),
                tvdb_id=_int(row, "tvdbId", fixture),
                title=_str(row, "title", fixture),
                air_date=_str(row, "airDate", fixture),
                air_date_utc=_str(row, "airDateUtc", fixture),
                runtime=_int(row, "runtime", fixture),
                monitored=_bool(row, "monitored", fixture),
                id=_int(row, "id", fixture),
                absolute_episode_number=_optional_int(row, "absoluteEpisodeNumber", fixture),
            )
        )
    return tuple(episodes)


def extract_movies() -> tuple[CapturedMovie, ...]:
    """Every movie ``bazarr_connect`` recorded from ``GET /movie``.

    ``bazarr_connect`` answers two movies (Blade Runner 2049 and Blade
    Runner); ``overseerr_library`` answers only the first. The two-movie
    fixture is the richer capture, so it is the one this seed is built from.
    """

    fixture = _BAZARR_CONNECT
    exchange = _find(load([fixture]), "radarr", "GET", "/api/v3/movie")
    body = _array(exchange.response_body, fixture, "$")

    movies: list[CapturedMovie] = []
    for entry in body:
        row = _object(entry, fixture, "$[movie]")
        movies.append(
            CapturedMovie(
                title=_str(row, "title", fixture),
                original_title=_str(row, "originalTitle", fixture),
                year=_int(row, "year", fixture),
                tmdb_id=_int(row, "tmdbId", fixture),
                imdb_id=_str(row, "imdbId", fixture),
                title_slug=_str(row, "titleSlug", fixture),
                path=_str(row, "path", fixture),
                folder_name=_str(row, "folderName", fixture),
                root_folder_path=_str(row, "rootFolderPath", fixture),
                quality_profile_id=_int(row, "qualityProfileId", fixture),
                monitored=_bool(row, "monitored", fixture),
                minimum_availability=_str(row, "minimumAvailability", fixture),
                added=_str(row, "added", fixture),
                id=_int(row, "id", fixture),
            )
        )
    return tuple(movies)


def extract_quality_profiles() -> tuple[CapturedProfile, ...]:
    """The six profiles ``recyclarr_sync`` recorded from Sonarr, in recorded order.

    Sonarr's, not Radarr's: the two applications ship six profiles under the same
    six names and the same six ids but disagree about what is in them, and one
    seeded library cannot be both (ADR-0028 Decision 10). Recyclarr's recorded
    profile write targets Sonarr, so Sonarr is the surface whose contents are
    reproduced and Radarr's differences are declared tolerances.
    """

    fixture = _RECYCLARR_SYNC
    exchange = _find(load([fixture]), "sonarr", "GET", "/api/v3/qualityprofile")
    body = _array(exchange.response_body, fixture, "$")

    profiles: list[CapturedProfile] = []
    for entry in body:
        row = _object(entry, fixture, "$[qualityprofile]")
        items = _nested_array(row, "items", fixture)
        groups = tuple(
            names for names in (_allowed_names(item, fixture) for item in items) if names
        )
        cutoff = _int(row, "cutoff", fixture)
        profiles.append(
            CapturedProfile(
                name=_str(row, "name", fixture),
                upgrade_allowed=_bool(row, "upgradeAllowed", fixture),
                cutoff=cutoff,
                cutoff_quality=_cutoff_quality(items, cutoff, fixture),
                groups=groups,
                id=_int(row, "id", fixture),
            )
        )
    return tuple(profiles)


def _allowed_names(item: object, fixture: str) -> tuple[str, ...]:
    """The names of the allowed qualities one profile item holds, in order.

    An item is either a single quality or a named group of them, and upstream
    carries an ``allowed`` flag on both levels. Only the leaves decide: a group
    flagged allowed whose qualities are not is a group that grabs nothing.
    """

    row = _object(item, fixture, "items[]")
    if "quality" in row:
        quality = _nested_object(row, "quality", fixture)
        if not _bool(row, "allowed", fixture):
            return ()
        return (_str(quality, "name", fixture),)
    return tuple(
        name
        for child in _nested_array(row, "items", fixture)
        for name in _allowed_names(child, fixture)
    )


def _cutoff_quality(items: Sequence[Any], cutoff: int, fixture: str) -> str:
    """The name the recorded ``cutoff`` id points at, group ids included."""

    for item in items:
        row = _object(item, fixture, "items[]")
        if "quality" in row:
            quality = _nested_object(row, "quality", fixture)
            if _int(quality, "id", fixture) == cutoff:
                return _str(quality, "name", fixture)
            continue
        children = _nested_array(row, "items", fixture)
        if _optional_int(row, "id", fixture) == cutoff:
            first = _object(children[0], fixture, "items[]") if children else {}
            return _str(_nested_object(first, "quality", fixture), "name", fixture)
        for child in children:
            grandchild = _object(child, fixture, "items[]")
            quality = _nested_object(grandchild, "quality", fixture)
            if _int(quality, "id", fixture) == cutoff:
                return _str(quality, "name", fixture)
    raise MalformedFixture(f"{fixture}: cutoff {cutoff} names no recorded quality")


def extract_root_folders() -> tuple[CapturedRootFolder, ...]:
    """The recorded root folder for each surface, from ``bazarr_connect``."""

    fixture = _BAZARR_CONNECT
    exchanges = load([fixture])

    root_folders: list[CapturedRootFolder] = []
    for surface in ("sonarr", "radarr"):
        exchange = _find(exchanges, surface, "GET", "/api/v3/rootfolder")
        body = _array(exchange.response_body, fixture, "$")
        for entry in body:
            row = _object(entry, fixture, "$[rootfolder]")
            root_folders.append(
                CapturedRootFolder(
                    surface=surface,
                    path=_str(row, "path", fixture),
                    id=_int(row, "id", fixture),
                )
            )
    return tuple(root_folders)
