"""Compatibility library writes, commands, queue and history (ADR-0029)."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import PurePosixPath
from threading import Lock
from typing import Any, Protocol, cast

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from solarr.acquisition.service import AcquisitionService
from solarr.host import WriteCoordinator
from solarr.library.catalog_refresh import CatalogRefreshService
from solarr.library.naming import NamingService
from solarr.library.writes import LibraryWriteService, item_key_from_external_ids
from solarr.log_text import counted
from solarr.media import (
    EpisodeChoice,
    LibraryTarget,
    MinimumAvailability,
    MovieRecord,
    SeriesNumbering,
    TvRecord,
    chosen_episode,
)
from solarr.media.movie import DEFAULT_MINIMUM_AVAILABILITY, movie_available
from solarr.plugins.metadata import MetadataProviderService
from solarr.plugins.registry import ActivationError
from solarr.queue import (
    AcquisitionRecord,
    AcquisitionState,
    AcquisitionTransition,
    RemovedEntry,
    SearchFailure,
)
from solarr.storage.details import TargetDetails
from solarr.storage.folders import normalize_root_path
from solarr.storage.projection import EPISODE, MOVIE, SERIES, native_item_key, native_target_key
from solarr.system.jobs import Job, JobService, JobState
from solarr_plugin_api import (
    EpisodeMetadata,
    MetadataIdentifier,
    MetadataKind,
    MetadataLookup,
    MetadataResult,
)

from .kernel import (
    SURFACES,
    Authenticate,
    ProviderFailedError,
    UpstreamError,
    answer,
    bare,
    document,
    guarded,
    integer,
)
from .library import parse_radarr_minimum_availability, parse_series_type
from .library_reads import (
    _episode_location,
    _movie,
    _movies,
    _series,
    _series_by_id,
)
from .metadata import movie_lookup_payload, series_lookup_payload
from .queue import CompatQueue, StatusCache
from .queue import paged as queue_page

__all__ = ["CompatWrites", "routes"]

logger = logging.getLogger(__name__)


class CompatWrites(CompatQueue, Protocol):
    library_writes: LibraryWriteService
    catalog_refresh: CatalogRefreshService
    metadata_providers: MetadataProviderService
    acquisitions: AcquisitionService
    jobs: JobService
    naming: NamingService
    writes: WriteCoordinator


Resolve = Callable[[Request], CompatWrites]


def status_caches() -> dict[str, StatusCache]:
    """One cache of client answers per surface, so alternating polls do not
    evict each other. The host that makes them closes them."""

    return {surface: StatusCache() for surface in SURFACES}


def routes(
    resolve: Resolve, authenticate: Authenticate, statuses: Mapping[str, StatusCache]
) -> list[Route]:
    async def lookup(
        request: Request, kind: MetadataKind, namespace: str, surface: str
    ) -> Response:
        writes = resolve(request)
        result = await run_in_threadpool(_lookup_with_id, writes, kind, namespace, request)
        if result is None:
            return answer(surface, [])
        return answer(
            surface,
            [await run_in_threadpool(_lookup_row, writes, kind, result[1], requested_id=result[2])],
        )

    async def add(request: Request, surface: str) -> Response:
        resource, remote_id = await run_in_threadpool(
            _add, resolve(request), surface, await document(request)
        )
        location = f"/{surface}/api/v3/movie/{remote_id}" if surface == MOVIE.surface else None
        return answer(surface, resource, 201, location)

    async def target_monitor(request: Request, surface: str, resource: str) -> Response:
        payload = await document(request)
        result = await run_in_threadpool(
            _monitor_target,
            resolve(request),
            surface,
            resource,
            _put_id(request, payload),
            payload,
        )
        # Upstream's `[RestPutById]` answers `Accepted(id)`: 202 and the resource.
        return bare(surface, 404) if result is None else answer(surface, result, 202)

    async def episode_monitor(request: Request) -> Response:
        await run_in_threadpool(_monitor_episodes, resolve(request), await document(request))
        return Response(status_code=200)

    # The one RefreshMonitoredDownloads command this host answers with; see
    # `_refresh_command`.
    refresh: list[Job] = []
    refresh_lock = Lock()

    async def command_post(request: Request, surface: str) -> Response:
        writes = resolve(request)
        payload = await document(request)
        if payload.get("name") == _REFRESH_DOWNLOADS:
            job = await run_in_threadpool(_refresh_command, writes, refresh, refresh_lock)
        else:
            job = await run_in_threadpool(_submit_command, writes, surface, payload)
        return answer(surface, _job_payload(job))

    async def command_get(request: Request, surface: str) -> Response:
        try:
            job = await run_in_threadpool(resolve(request).jobs.get, _path_id(request, "job_id"))
        except LookupError:
            return bare(surface, 404)
        return answer(surface, _job_payload(job))

    async def queue_records(request: Request, surface: str) -> Response:
        payload = await run_in_threadpool(
            queue_page, resolve(request), surface, request, statuses[surface]
        )
        return answer(surface, payload)

    async def history_records(request: Request, surface: str) -> Response:
        payload = await run_in_threadpool(_history_page, resolve(request), surface, request)
        return answer(surface, payload)

    async def movie_lookup(request: Request) -> Response:
        return await lookup(request, MetadataKind.MOVIE, "tmdb", MOVIE.surface)

    async def series_lookup(request: Request) -> Response:
        return await lookup(request, MetadataKind.SERIES, "tvdb", SERIES.surface)

    async def movie_add(request: Request) -> Response:
        return await add(request, MOVIE.surface)

    async def series_add(request: Request) -> Response:
        return await add(request, SERIES.surface)

    async def movie_monitor(request: Request) -> Response:
        return await target_monitor(request, MOVIE.surface, MOVIE.resource)

    async def series_monitor(request: Request) -> Response:
        return await target_monitor(request, SERIES.surface, SERIES.resource)

    built = [
        Route("/radarr/api/v3/movie/lookup", guarded(authenticate, movie_lookup), methods=["GET"]),
        Route("/radarr/api/v3/movie", guarded(authenticate, movie_add), methods=["POST"]),
        # `[RestPutById]` is `HttpPut("{id:int?}")` upstream, so the id may
        # live only in the body; Seerr's existing-title path sends it so.
        Route("/radarr/api/v3/movie", guarded(authenticate, movie_monitor), methods=["PUT"]),
        Route(
            "/radarr/api/v3/movie/{remote_id:int}",
            guarded(authenticate, movie_monitor),
            methods=["PUT"],
        ),
        Route(
            "/sonarr/api/v3/series/lookup", guarded(authenticate, series_lookup), methods=["GET"]
        ),
        Route("/sonarr/api/v3/series", guarded(authenticate, series_add), methods=["POST"]),
        Route("/sonarr/api/v3/series", guarded(authenticate, series_monitor), methods=["PUT"]),
        Route(
            "/sonarr/api/v3/series/{remote_id:int}",
            guarded(authenticate, series_monitor),
            methods=["PUT"],
        ),
        Route(
            "/sonarr/api/v3/episode/monitor",
            guarded(authenticate, episode_monitor),
            methods=["PUT"],
        ),
    ]
    for surface in SURFACES:

        async def post(request: Request, surface: str = surface) -> Response:
            return await command_post(request, surface)

        async def get(request: Request, surface: str = surface) -> Response:
            return await command_get(request, surface)

        async def queue(request: Request, surface: str = surface) -> Response:
            return await queue_records(request, surface)

        async def history(request: Request, surface: str = surface) -> Response:
            return await history_records(request, surface)

        prefix = f"/{surface}/api/v3"
        built.extend(
            (
                Route(f"{prefix}/command", guarded(authenticate, post), methods=["POST"]),
                Route(
                    f"{prefix}/command/{{job_id:int}}", guarded(authenticate, get), methods=["GET"]
                ),
                Route(f"{prefix}/queue", guarded(authenticate, queue), methods=["GET"]),
                Route(f"{prefix}/history", guarded(authenticate, history), methods=["GET"]),
            )
        )
    return built


_MAX_SQLITE_INT = (1 << 63) - 1


def _lookup_with_id(
    writes: CompatWrites, kind: MetadataKind, namespace: str, request: Request
) -> tuple[str, MetadataResult, int | None] | None:
    prefix, separator, value = request.query_params.get("term", "").partition(":")
    cleaned = value.strip()
    if separator != ":" or prefix.casefold() != namespace or not cleaned:
        raise UpstreamError(f"term must be {namespace}:<id>", property_name="term")
    ext_id: int | None = None
    if cleaned.isascii() and cleaned.isdigit():
        if len(cleaned) > 19:
            raise UpstreamError(f"term must be {namespace}:<id>", property_name="term")
        parsed_id = int(cleaned)
        if parsed_id > _MAX_SQLITE_INT:
            raise UpstreamError(f"term must be {namespace}:<id>", property_name="term")
        if parsed_id > 0:
            ext_id = parsed_id
    if ext_id is not None:
        owner = (
            "movie"
            if kind is MetadataKind.MOVIE and namespace == "tmdb"
            else "tv"
            if kind is MetadataKind.SERIES and namespace == "tvdb"
            else None
        )
        if owner is not None:
            held_keys = (
                writes.library.movie_keys_by_tmdb(owner, ext_id)
                if owner == "movie"
                else writes.library.tv_keys_by_tvdb(owner, ext_id)
            )
            if held_keys:
                stored = writes.target_metadata.get(LibraryTarget(owner, held_keys[0]))
                if stored is not None:
                    return stored.provider_instance_key, stored.result, ext_id
    try:
        key, result = writes.metadata_providers.resolve_with_provider(
            MetadataLookup(kind, MetadataIdentifier(namespace, cleaned))
        )
    except ActivationError as error:
        raise ProviderFailedError(str(error), status=503) from None
    except (LookupError, ValueError) as error:
        raise UpstreamError(str(error), property_name="term") from None
    return None if result is None else (key, result, ext_id)


def _lookup(
    writes: CompatWrites, kind: MetadataKind, namespace: str, request: Request
) -> tuple[str, MetadataResult] | None:
    found = _lookup_with_id(writes, kind, namespace, request)
    return None if found is None else (found[0], found[1])


def _lookup_row(
    writes: CompatWrites,
    kind: MetadataKind,
    metadata: MetadataResult,
    *,
    requested_id: int | None = None,
) -> dict[str, object]:
    """One lookup candidate, answered as the library resource when it is held.

    Upstream's metadata search answers ``FindByTmdbId``/``FindByTvdbId`` in place
    of the provider's record when the library already has the title (Radarr and
    Sonarr ``SkyHookProxy.SearchForNewMovie``/``SearchForNewSeries``). That is
    how a client tells an existing title — ``id`` set, with its path, monitoring
    and seasons — from a new one, and Seerr branches on exactly that. The
    lookup-only keys (``folder``, ``remotePoster``) stay beside the library's.
    """

    movie = kind is MetadataKind.MOVIE
    row = movie_lookup_payload(metadata) if movie else series_lookup_payload(metadata)
    external = integer(row.get("tmdbId" if movie else "tvdbId")) or requested_id
    if not external:
        return row
    held = _movies(writes, external) if movie else _series(writes, external)
    return row if not held else {**row, **held[0]}


def _add(
    writes: CompatWrites, surface: str, payload: Mapping[str, Any]
) -> tuple[dict[str, object], int]:
    tag_ids = _compat_tag_ids(payload)
    movie = surface == MOVIE.surface
    namespace, id_field = ("tmdb", "tmdbId") if movie else ("tvdb", "tvdbId")
    kind = MetadataKind.MOVIE if movie else MetadataKind.SERIES
    external_id = integer(payload.get(id_field))
    if external_id is None or external_id < 1:
        raise UpstreamError(f"{id_field} must be a positive integer", property_name=id_field)
    owner = "movie" if movie else "tv"
    # Upstream's PostValidator runs `MovieExistsValidator` on `TmdbId` /
    # `SeriesExistsValidator` on `TvdbId`: a lookup by external id, not by
    # Solarr's target key, because an imported title keeps its upstream slug
    # key and a native add would otherwise make it a second target.
    held = (
        writes.library.movie_keys_by_tmdb(owner, external_id)
        if movie
        else writes.library.tv_keys_by_tvdb(owner, external_id)
    )
    if held:
        kind_name = "movie" if movie else "series"
        raise UpstreamError(
            f"This {kind_name} has already been added",
            property_name=id_field[0].upper() + id_field[1:],
            code=f"{kind_name.capitalize()}ExistsValidator",
        )
    profile_key = _projected_key(
        writes, surface, "qualityprofile", payload.get("qualityProfileId"), "qualityProfileId"
    )
    root_key, root_path = _root(writes, surface, payload)
    try:
        provider_key, metadata = writes.metadata_providers.resolve_with_provider(
            MetadataLookup(kind, MetadataIdentifier(namespace, str(external_id)))
        )
    except ActivationError as error:
        raise ProviderFailedError(str(error), status=500) from None
    except (LookupError, ValueError) as error:
        raise UpstreamError(str(error), property_name=id_field) from None
    if metadata is None:
        raise UpstreamError(
            f"no {kind.value} was found for {namespace}:{external_id}", property_name=id_field
        )
    monitored = payload.get("monitored", True)
    if not isinstance(monitored, bool):
        raise UpstreamError("monitored must be a boolean", property_name="monitored")
    minimum_availability = _minimum_availability(payload) if movie else None
    numbering = None if movie else _series_type(payload)
    # Upstream files a new title under its root by the configured folder
    # format; so does this surface, through the owner's naming (ADR-0050).
    folder = writes.naming.metadata_folder(owner, metadata)
    path = payload.get("path", str(PurePosixPath(root_path) / folder))
    if not isinstance(path, str) or not path:
        raise UpstreamError("path must be a non-blank string", property_name="path")
    now = datetime.now(UTC)
    options = payload.get("addOptions")
    option_values = cast("Mapping[str, object]", options) if isinstance(options, dict) else None
    item_monitoring = (
        True if movie else _added_episode_monitoring(metadata, payload, option_values, now.date())
    )
    try:
        record: MovieRecord | TvRecord
        if movie:
            record = writes.library_writes.add_movie(
                metadata,
                owner=owner,
                provider_instance_key=provider_key,
                refreshed=now,
                root_folder_key=root_key,
                profile_key=profile_key,
                path=path,
                monitored=monitored,
                minimum_availability=minimum_availability,
            )
        else:
            record = writes.library_writes.add_series(
                metadata,
                owner=owner,
                provider_instance_key=provider_key,
                refreshed=now,
                root_folder_key=root_key,
                profile_key=profile_key,
                path=path,
                monitored=monitored,
                item_monitoring=item_monitoring,
                monitor_new_items=_monitor_new_items(payload) != "none",
                numbering=numbering,
            )
    except (FileExistsError, LookupError, TypeError, ValueError) as error:
        # A key collision past the external-id check above is a different
        # title holding this key, so it is reported as what it is rather than
        # as upstream's "already added".
        raise UpstreamError(str(error)) from None
    resource_name = MOVIE.resource if movie else SERIES.resource
    remote_id = writes.compat_ids.remote_id(
        surface, resource_name, native_target_key(record.target.owner, record.target.key)
    )
    assert remote_id is not None
    writes.compat_tags.replace_assignments(surface, record.target, tag_ids)
    search_key = "searchForMovie" if movie else "searchForMissingEpisodes"
    if option_values is not None and option_values.get(search_key) is True:
        # Sonarr's post-add search is `MissingEpisodeSearchCommand(seriesId)`
        # (SeriesScannedHandler): the monitored, fileless, aired episodes only,
        # so a request for one season never searches the rest of the show.
        native = native_target_key(record.target.owner, record.target.key)
        if isinstance(record, MovieRecord) and not movie_available(
            minimum_availability or DEFAULT_MINIMUM_AVAILABILITY, metadata, now.date()
        ):
            # Radarr's post-add `MoviesSearchCommand` is not user-invoked, so
            # it searches a movie only once it is available (ADR-0060).
            logger.info(
                "%s is not yet available; the post-add search is left to RSS and the sweep",
                record.title,
            )
        elif isinstance(record, MovieRecord):
            items = _record_items(record)
            writes.jobs.submit(
                "MoviesSearch",
                {"target": native, "items": list(items)},
                lambda: {"acquisitionId": writes.acquisitions.start(record.target, items).id},
            )
        elif missing := _missing_items(writes, record, now.date()):
            series = record
            writes.jobs.submit(
                "MissingEpisodeSearch",
                {"target": native, "items": list(missing)},
                lambda: _search_episodes(writes, [(series, missing)]),
            )
    resource = _movie(writes, remote_id) if movie else _series_by_id(writes, remote_id)
    if resource is None:
        # Removed between the write and this read: the add happened, but there
        # is no resource left to answer it with.
        raise UpstreamError(f"the added {resource_name} is no longer in the library")
    resource["addOptions"] = (
        dict(option_values) if option_values is not None else dict[str, object]()
    )
    return resource, remote_id


def _projected_key(
    writes: CompatWrites, surface: str, resource: str, raw: object, field: str
) -> str:
    remote_id = integer(raw)
    key = None if remote_id is None else writes.compat_ids.native_key(surface, resource, remote_id)
    if key is None:
        raise UpstreamError(f"unknown {field}: {raw!r}", property_name=field)
    return key


def _root(writes: CompatWrites, surface: str, payload: Mapping[str, Any]) -> tuple[str, str]:
    if payload.get("rootFolderId") is not None:
        key = _projected_key(writes, surface, "rootfolder", payload["rootFolderId"], "rootFolderId")
        try:
            return key, writes.root_folders.get(key).path
        except LookupError:
            raise UpstreamError(
                f"unknown rootFolderId: {payload['rootFolderId']!r}", property_name="rootFolderId"
            ) from None
    path = payload.get("rootFolderPath")
    if not isinstance(path, str) or not path:
        raise UpstreamError(
            "rootFolderPath must be a non-blank string", property_name="rootFolderPath"
        )
    # Exact first; then the normalized spelling, since a client may still hold
    # ``/tv/`` from a read made before migration 0042 normalized the path.
    folders = writes.root_folders.list()
    for wanted in dict.fromkeys((path, normalize_root_path(path))):
        for folder in folders:
            if (
                folder.path == wanted
                and writes.compat_ids.remote_id(surface, "rootfolder", folder.key) is not None
            ):
                return folder.key, folder.path
    raise UpstreamError(f"unknown rootFolderPath: {path!r}", property_name="rootFolderPath")


def _record_items(record: MovieRecord | TvRecord) -> tuple[str, ...]:
    if isinstance(record, MovieRecord):
        return tuple(edition.item.key for edition in record.editions)
    return tuple(episode.item.key for episode in record.episodes)


# Sonarr's `MonitorTypes`, as the pinned v3 OpenAPI spells them.
_MONITOR_TYPES = frozenset(
    {
        "unknown",
        "all",
        "future",
        "missing",
        "existing",
        "firstSeason",
        "lastSeason",
        "latestSeason",
        "pilot",
        "recent",
        "monitorSpecials",
        "unmonitorSpecials",
        "none",
        "skip",
    }
)


#: The types that choose by season and air date alone, which the native add
#: offers too.
_EPISODE_CHOICES = {
    "all": EpisodeChoice.ALL,
    "missing": EpisodeChoice.ALL,
    "future": EpisodeChoice.FUTURE,
    "recent": EpisodeChoice.RECENT,
    "firstSeason": EpisodeChoice.FIRST_SEASON,
    "lastSeason": EpisodeChoice.LATEST_SEASON,
    "latestSeason": EpisodeChoice.LATEST_SEASON,
    "pilot": EpisodeChoice.PILOT,
}


def _requested_seasons(payload: Mapping[str, Any]) -> dict[int, bool]:
    raw = payload.get("seasons", [])
    if not isinstance(raw, list):
        raise UpstreamError("seasons must be an array", property_name="seasons")
    seasons: dict[int, bool] = {}
    for entry in cast("Sequence[object]", raw):
        values: Mapping[str, object] = (
            cast("Mapping[str, object]", entry) if isinstance(entry, dict) else {}
        )
        number = integer(values.get("seasonNumber"))
        monitored = values.get("monitored", False)
        if number is None or not isinstance(monitored, bool):
            raise UpstreamError(
                "seasons must carry an integer seasonNumber and a boolean monitored",
                property_name="seasons",
            )
        seasons[number] = monitored
    return seasons


def _added_episode_monitoring(
    metadata: MetadataResult,
    payload: Mapping[str, Any],
    options: Mapping[str, object] | None,
    today: date,
) -> dict[str, bool]:
    """Each new episode's flag, as Sonarr settles it for a series it just added.

    Upstream does this in two passes. ``RefreshSeriesService.UpdateSeasons``
    takes each season's flag from the request, defaulting an unlisted one to
    ``monitorNewItems == all`` (season 0 to off), and
    ``RefreshEpisodeService.GetMonitoredStatus`` gives a new episode its
    season's flag. ``EpisodeMonitoredService.SetEpisodeMonitoredStatus`` then
    applies ``addOptions``: an explicit ``monitor`` replaces the flags outright,
    and none at all (``unknown``, which is what Seerr sends) takes the legacy
    path driven by ``ignoreEpisodesWithFiles``/``ignoreEpisodesWithoutFiles``.
    A series being added has no files yet, so every "has file" test is false.
    """

    requested = _requested_seasons(payload)
    new_items = _monitor_new_items(payload) or "all"
    values = options or {}
    monitor = values.get("monitor", "unknown")
    if monitor not in _MONITOR_TYPES:
        raise UpstreamError(f"unknown monitor type: {monitor!r}", property_name="monitor")
    numbers = {episode.season for episode in metadata.episodes}
    season_flags = {
        number: requested.get(number, number != 0 and new_items == "all") for number in numbers
    }

    def created(episode: EpisodeMetadata) -> bool:
        if episode.number == 0 and episode.season != 1:
            return False
        return season_flags[episode.season]

    def aired(episode: EpisodeMetadata) -> bool:
        return _aired(episode.air_date, today)

    def settled(episode: EpisodeMetadata) -> bool:
        season = episode.season
        if isinstance(monitor, str) and monitor in _EPISODE_CHOICES:
            return chosen_episode(
                _EPISODE_CHOICES[monitor],
                season,
                episode.number,
                episode.air_date,
                seasons=numbers,
                today=today,
            )
        match monitor:
            case "unknown":
                if not season_flags[season]:
                    return False
                if aired(episode):
                    return values.get("ignoreEpisodesWithoutFiles") is not True
                return created(episode)
            case "skip":
                return created(episode)
            case "existing" | "none":
                return False
            case "monitorSpecials":
                return True if season == 0 else created(episode)
            case _:  # unmonitorSpecials
                return False if season == 0 else created(episode)

    return {
        item_key_from_external_ids((episode.identifier,)): settled(episode)
        for episode in metadata.episodes
    }


def _aired(air_date: date | None, today: date) -> bool:
    """Upstream's ``AirDateUtc < now``, over the date Solarr stores.

    Solarr keeps an episode's air date without a time of day, so an episode
    dated today may not have aired yet. Counting it would search for a release
    that cannot exist; leaving it out only defers it to the next search.
    """

    return air_date is not None and air_date < today


def _missing_items(
    writes: CompatWrites, record: TvRecord, today: date, monitored: bool | None = True
) -> tuple[str, ...]:
    """Sonarr's MissingEpisodeSearch set: fileless, aired, with the wanted flag.

    ``monitored`` is the command's ``Monitored`` (``e.Monitored == monitored``);
    ``None`` takes every flag, for a series that is itself unmonitored.
    """

    flags = writes.details.monitored_items(record.target)
    present = {item.item_key for item in writes.item_files.list(record.target)}
    return tuple(
        episode.item.key
        for episode in record.episodes
        if (monitored is None or flags.get(episode.item.key, False) == monitored)
        and episode.item.key not in present
        and _aired(episode.air_date, today)
    )


# Upstream's bulk search runs every wanted group with no ceiling, but each of
# its season searches is a single indexer query. Here the episodes a season
# search did not grab fan out to one full automatic search per
# episode across every indexer, on the single-worker generic job lane — so a
# library-wide sweep could hold that lane (health checks, other commands) for a
# long time. Past this many searches a job stops and reports the rest as
# deferred. They stay monitored and missing, so the next missing search or RSS
# pass picks them up. 25 covers a typical season searched episode by episode
# together with its pack attempt.
MAX_SEARCHES_PER_JOB = 25

# Search failures meaning no indexer could be asked at all: asking again for
# single episodes in the same job would only repeat the failure.
_NOTHING_ANSWERED = frozenset(
    (SearchFailure.INDEXERS_UNAVAILABLE, SearchFailure.NO_ELIGIBLE_INDEXERS)
)


def _search_episodes(
    writes: CompatWrites, groups: Sequence[tuple[TvRecord, Sequence[str]]]
) -> dict[str, object]:
    """Search wanted episodes the way Sonarr's ``SearchForBulkEpisodes`` does.

    Upstream skips an episode already in its queue, groups the rest by series
    and season, and runs a season search for a group of several and an episode
    search for a group of one, catching and logging each group's failure so
    the rest still run. Its season search takes a season pack or
    single-episode releases alike (``EpisodeRequestedSpecification`` asks only
    that a release touch a requested episode), and so does a Solarr season
    scope. An acquisition grabs one release, where upstream grabs
    every non-overlapping one its season search accepted, so the episodes the
    grab did not cover fall back to one acquisition each. A season scope that
    raised gets no fallback: it may have dispatched, and a second grab would
    duplicate it. Specials are never a season scope.

    Answers the acquisitions started, the failures caught, and the episodes
    deferred by ``MAX_SEARCHES_PER_JOB`` or because no indexer answered.
    """

    started: list[str] = []
    errors: list[dict[str, object]] = []
    deferred: list[str] = []
    budget = MAX_SEARCHES_PER_JOB
    halted = False
    live = {
        (acquisition.target, key)
        for acquisition in writes.acquisitions.live()
        for key in acquisition.item_keys
    }

    def attempt(target: LibraryTarget, native: str, keys: tuple[str, ...]) -> frozenset[str] | None:
        """Start one scope; the items its grab covers, or ``None`` when it raised."""

        nonlocal budget, halted
        budget -= 1
        try:
            record = writes.acquisitions.start(target, keys)
        except (RuntimeError, LookupError, ValueError) as error:
            logger.warning("missing-episode search for %s %s failed: %s", native, keys, error)
            errors.append({"target": native, "items": list(keys), "message": str(error)})
            return None
        started.append(record.id)
        if record.state is AcquisitionState.GRABBED:
            return frozenset(record.item_keys)
        if record.search_failure in _NOTHING_ANSWERED:
            halted = True
        return frozenset()

    for record, items in groups:
        native = native_target_key(record.target.owner, record.target.key)
        wanted = {key for key in items if (record.target, key) not in live}
        seasons: dict[int, list[str]] = {}
        for episode in record.episodes:
            if episode.item.key in wanted:
                seasons.setdefault(episode.season, []).append(episode.item.key)
        for season in sorted(seasons):
            keys = seasons[season]
            if season != 0 and len(keys) > 1:
                if halted or budget <= 0:
                    deferred.extend(native_item_key(native, key) for key in keys)
                    continue
                grabbed = attempt(record.target, native, tuple(keys))
                if grabbed is None:
                    # Raised: it may have dispatched, so no episode fallback.
                    continue
                if halted:
                    deferred.extend(native_item_key(native, key) for key in keys)
                    continue
                keys = [key for key in keys if key not in grabbed]
            for key in keys:
                if halted or budget <= 0:
                    deferred.append(native_item_key(native, key))
                    continue
                attempt(record.target, native, (key,))
    if deferred:
        logger.info(
            "missing-episode search deferred %s to a later search",
            counted(len(deferred), "episode"),
        )
    return {"acquisitionIds": started, "errors": errors, "deferred": deferred}


def _monitor_target(
    writes: CompatWrites, surface: str, resource: str, remote_id: int, payload: Mapping[str, Any]
) -> dict[str, object] | None:
    native = writes.compat_ids.native_key(surface, resource, remote_id)
    if native is None:
        return None
    owner, _, key = native.partition("/")
    target = LibraryTarget(owner, key)
    existing = writes.details.get(target)
    if existing is None:
        return None
    monitored = payload.get("monitored")
    if not isinstance(monitored, bool):
        raise UpstreamError("monitored must be a boolean", property_name="monitored")
    tag_ids = _compat_tag_ids(payload)
    seasons = _season_changes(writes, target, payload) if surface == SERIES.surface else {}
    # Sonarr's `SeriesResource.ToModel` stores `monitorNewItems` on PUT; a
    # request without it keeps the stored value (ADR-0056).
    new_items = _monitor_new_items(payload) if surface == SERIES.surface else None
    # Radarr's `MovieResource.ToModel` stores `minimumAvailability` on PUT, and
    # an absent one is the resource's default, `released` (ADR-0060).
    minimum = _minimum_availability(payload) if surface == MOVIE.surface else None
    # Sonarr's does the same with `seriesType`, whose default is `standard` (ADR-0098).
    numbering = _series_type(payload) if surface == SERIES.surface else None

    def store() -> None:
        writes.details.record(
            TargetDetails(target, existing.path, monitored, existing.added, existing.root_folder),
            created=False,
        )
        writes.details.set_monitoring(target, items=seasons)
        if new_items is not None:
            writes.details.set_monitor_new_items(target, new_items == "all")
        if minimum is not None:
            writes.library.set_minimum_availability(target, minimum.value)
        if numbering is not None:
            writes.library.set_series_numbering(target, numbering.value)
        writes.compat_tags.replace_assignments(surface, target, tag_ids)

    # One write: a refresh reads and replaces the whole series, and must not
    # do so around half of this.
    writes.writes.run(store)
    return (
        _movie(writes, remote_id) if surface == MOVIE.surface else _series_by_id(writes, remote_id)
    )


def _season_changes(
    writes: CompatWrites, target: LibraryTarget, payload: Mapping[str, Any]
) -> dict[str, bool]:
    """The episode flags a series PUT's ``seasons`` implies.

    Sonarr's ``SeriesService.UpdateSeries`` compares each submitted season's
    flag with the stored one and, where it changed, sets every episode of that
    season to it (``SetEpisodeMonitoredBySeason``); an unchanged season leaves
    its episodes' own flags alone. Solarr stores no season flag of its own, so
    the stored one is the flag the series read answers: monitored when any of
    its episodes is.
    """

    if "seasons" not in payload:
        return {}
    requested = _requested_seasons(payload)
    record = writes.library.tv_record(target)
    flags = writes.details.monitored_items(target)
    by_season: dict[int, list[str]] = {}
    for episode in record.episodes:
        by_season.setdefault(episode.season, []).append(episode.item.key)
    changes: dict[str, bool] = {}
    for number, monitored in requested.items():
        keys = by_season.get(number, [])
        if keys and any(flags.get(key, False) for key in keys) != monitored:
            changes.update(dict.fromkeys(keys, monitored))
    return changes


def _compat_tag_ids(payload: Mapping[str, Any]) -> tuple[int, ...]:
    raw = payload.get("tags", [])
    if not isinstance(raw, list):
        raise UpstreamError("tags must be an array of integers", property_name="tags")
    values = cast("Sequence[object]", raw)
    resolved = tuple(integer(value) for value in values)
    if any(value is None or value < 1 for value in resolved):
        raise UpstreamError("tags must be an array of positive integers", property_name="tags")
    return tuple(dict.fromkeys(cast("tuple[int, ...]", resolved)))


def _monitor_episodes(writes: CompatWrites, payload: Mapping[str, Any]) -> None:
    ids, monitored = payload.get("episodeIds"), payload.get("monitored")
    if not isinstance(ids, list):
        raise UpstreamError("episodeIds must be an array of integers", property_name="episodeIds")
    entries = cast("Sequence[object]", ids)
    if any(integer(item) is None for item in entries):
        raise UpstreamError("episodeIds must be an array of integers", property_name="episodeIds")
    if not isinstance(monitored, bool):
        raise UpstreamError("monitored must be a boolean", property_name="monitored")
    resolved: list[tuple[LibraryTarget, str]] = []
    for raw in entries:
        remote_id = integer(raw)
        assert remote_id is not None
        native = writes.compat_ids.native_key(EPISODE.surface, EPISODE.resource, remote_id)
        found = None if native is None else _find_episode(writes, native)
        if found is None:
            raise UpstreamError(f"unknown episode id: {raw}", property_name="episodeIds")
        resolved.append(found)
    for target, item_key in resolved:
        writes.details.monitor_item(target, item_key, monitored=monitored)


def _find_episode(writes: CompatWrites, native_item: str) -> tuple[LibraryTarget, str] | None:
    located = _episode_location(writes, native_item)
    return None if located is None else (located[0].target, located[1])


_REFRESH_DOWNLOADS = "RefreshMonitoredDownloads"


def _refresh_command(writes: CompatWrites, remembered: list[Job], lock: Lock) -> Job:
    """The single RefreshMonitoredDownloads command this host keeps answering.

    Upstream's DownloadMonitoringService re-reads the download clients.
    Solarr's acquisition monitor already reconciles them on its own cadence and
    its queue reads the durable result, so the command has nothing to do; it
    must only be accepted, because Seerr's download tracker abandons its queue
    read when it is refused. Seerr sends it every minute per server and ignores
    the answer, so rather than store a job row per call, every call answers
    the same stored command — upstream's CommandQueueManager likewise answers a
    duplicate with the command it already has. Its id stays readable through
    ``GET /command/{id}``.
    """

    with lock:
        job: Job | None = None
        if remembered:
            assert remembered[0].id is not None
            try:
                job = writes.jobs.get(remembered[0].id)
            except LookupError:
                job = None
        else:
            # Once per process. The job store has no query by kind, and this
            # surface does not add one; the scan's cost is paid on first use.
            job = next(
                (
                    stored
                    for stored in reversed(writes.jobs.list())
                    if stored.kind == _REFRESH_DOWNLOADS
                ),
                None,
            )
        # A failed command (a restart interrupts a running job into FAILED)
        # would otherwise be answered forever; it is replaced instead.
        if job is None or job.state is JobState.FAILED:
            job = writes.jobs.submit(_REFRESH_DOWNLOADS, {"name": _REFRESH_DOWNLOADS}, dict)
        remembered[:] = [job]
        return job


def _submit_command(writes: CompatWrites, surface: str, payload: Mapping[str, Any]) -> Job:
    name = payload.get("name")
    supported = {"MoviesSearch", "SeriesSearch", "EpisodeSearch"}
    supported.add("RefreshSeries" if surface == SERIES.surface else "RefreshMovie")
    if surface == SERIES.surface:
        supported.add("MissingEpisodeSearch")
    if name not in supported:
        raise UpstreamError(f"unsupported command: {name!r}", property_name="name")
    assert isinstance(name, str)
    if name in {"RefreshSeries", "RefreshMovie"}:
        refresh_targets = _refresh_targets(writes, surface, payload)
        return writes.jobs.submit(
            name, dict(payload), lambda: _refresh_catalog(writes.catalog_refresh, refresh_targets)
        )
    if name == "MissingEpisodeSearch":
        groups = _missing_targets(writes, payload)
        return writes.jobs.submit(
            name,
            dict(payload),
            lambda: _search_episodes(writes, groups),
        )
    targets = _command_targets(writes, surface, name, payload)

    def run() -> Mapping[str, object]:
        # A target with nothing to search starts nothing (a SeriesSearch of an
        # unmonitored series). The shape follows what was asked for: one
        # target answers its one acquisition, anything else answers a list.
        ids = [writes.acquisitions.start(target, items).id for target, items in targets if items]
        if len(targets) == 1 and len(ids) == 1:
            return {"acquisitionId": ids[0]}
        return {"acquisitionIds": ids}

    return writes.jobs.submit(name, dict(payload), run)


def _minimum_availability(payload: Mapping[str, Any]) -> MinimumAvailability:
    """A movie write's ``minimumAvailability``; absent is Radarr's default."""

    if "minimumAvailability" not in payload:
        return DEFAULT_MINIMUM_AVAILABILITY
    parsed = parse_radarr_minimum_availability(payload["minimumAvailability"])
    if parsed is None:
        raise UpstreamError(
            "minimumAvailability must be one of tba, announced, inCinemas or released",
            property_name="minimumAvailability",
        )
    return parsed


def _series_type(payload: Mapping[str, Any]) -> SeriesNumbering:
    """A series write's ``seriesType``; absent is Sonarr's default."""

    if "seriesType" not in payload:
        return SeriesNumbering.STANDARD
    parsed = parse_series_type(payload["seriesType"])
    if parsed is None:
        raise UpstreamError(
            "seriesType must be one of standard, daily or anime", property_name="seriesType"
        )
    return parsed


def _monitor_new_items(payload: Mapping[str, Any]) -> str | None:
    """Sonarr's ``NewItemMonitorTypes``, read case-blind as its enum converter
    does; None when the request leaves it out or sends null."""

    value: object = payload.get("monitorNewItems")
    if value is None:
        return None
    if isinstance(value, str) and value.casefold() in {"all", "none"}:
        return value.casefold()
    raise UpstreamError("monitorNewItems must be all or none", property_name="monitorNewItems")


def _refresh_catalog(
    service: CatalogRefreshService, targets: list[LibraryTarget] | None
) -> dict[str, object]:
    """Run a refresh command; it fails, as upstream's does, when no title refreshed."""

    result = service.refresh_many(targets)
    if result["failed"] and not result["refreshed"]:
        raise RuntimeError(str(result["summary"]))
    return result


def _refresh_targets(
    writes: CompatWrites, surface: str, payload: Mapping[str, Any]
) -> list[LibraryTarget] | None:
    """The titles a refresh command names; None is every title of its kind.

    Sonarr's ``RefreshSeriesCommand`` takes ``seriesIds`` and, as a legacy
    shim, a single ``seriesId``; Radarr's ``RefreshMovieCommand`` takes
    ``movieIds``. An empty list refreshes the whole library, and a manual
    refresh does not skip titles (``RefreshSeriesService.Execute``). An id
    the host does not hold is reported, as the search commands do.
    """

    movie = surface == MOVIE.surface
    field, singular = ("movieIds", None) if movie else ("seriesIds", "seriesId")
    raw_ids: object = payload.get(field)
    if raw_ids is None and singular is not None and payload.get(singular) is not None:
        raw_ids = [payload[singular]]
    if raw_ids is None or raw_ids == []:
        owner = "movie" if movie else "tv"
        records = writes.library.movie_records(owner) if movie else writes.library.tv_records(owner)
        return [record.target for record in records]
    if not isinstance(raw_ids, list):
        raise UpstreamError(f"{field} must be an array", property_name=field)
    resource = MOVIE.resource if movie else SERIES.resource
    targets: list[LibraryTarget] = []
    for raw in cast("Sequence[object]", raw_ids):
        remote_id = integer(raw)
        native = (
            None
            if remote_id is None
            else writes.compat_ids.native_key(surface, resource, remote_id)
        )
        if native is None:
            raise UpstreamError(f"unknown {resource} id: {raw}", property_name=field)
        owner, _, key = native.partition("/")
        targets.append(LibraryTarget(owner, key))
    return targets


def _missing_targets(
    writes: CompatWrites, payload: Mapping[str, Any]
) -> list[tuple[TvRecord, tuple[str, ...]]]:
    """Sonarr's ``MissingEpisodeSearchCommand``: one series, or the whole library.

    With a ``seriesId`` upstream takes that series' fileless, aired episodes
    whose flag equals ``monitored`` (default true) — and an id it does not have
    is simply nothing to search. Without one, ``monitored`` means monitored
    episodes of monitored series, and false means the rest: an unmonitored
    episode, or any episode of an unmonitored series.
    """

    today = datetime.now(UTC).date()
    monitored = payload.get("monitored", True)
    if not isinstance(monitored, bool):
        raise UpstreamError("monitored must be a boolean", property_name="monitored")
    raw = payload.get("seriesId")
    if raw is not None:
        remote_id = integer(raw)
        if remote_id is None:
            raise UpstreamError("seriesId must be an integer", property_name="seriesId")
        native = writes.compat_ids.native_key(SERIES.surface, SERIES.resource, remote_id)
        if native is None:
            return []
        owner, _, key = native.partition("/")
        try:
            record = writes.library.tv_record(LibraryTarget(owner, key))
        except LookupError:
            return []
        found = [(record, _missing_items(writes, record, today, monitored))]
    else:
        found: list[tuple[TvRecord, tuple[str, ...]]] = []
        for record in writes.library.tv_records("tv"):
            details = writes.details.get(record.target)
            series_monitored = details is None or details.monitored
            if monitored and not series_monitored:
                continue
            wanted: bool | None = monitored if series_monitored else None
            found.append((record, _missing_items(writes, record, today, wanted)))
    return [(record, items) for record, items in found if items]


def _command_targets(
    writes: CompatWrites, surface: str, name: str, payload: Mapping[str, Any]
) -> list[tuple[LibraryTarget, tuple[str, ...]]]:
    if name == "EpisodeSearch":
        raw_ids = payload.get("episodeIds")
        if not isinstance(raw_ids, list) or not raw_ids:
            raise UpstreamError("episodeIds must be a non-empty array", property_name="episodeIds")
        grouped: dict[LibraryTarget, list[str]] = {}
        for raw in cast("Sequence[object]", raw_ids):
            remote_id = integer(raw)
            native = (
                None
                if remote_id is None
                else writes.compat_ids.native_key(EPISODE.surface, EPISODE.resource, remote_id)
            )
            found = None if native is None else _find_episode(writes, native)
            if found is None:
                raise UpstreamError(f"unknown episode id: {raw}", property_name="episodeIds")
            grouped.setdefault(found[0], []).append(found[1])
        return [(target, tuple(items)) for target, items in grouped.items()]

    movie = name == "MoviesSearch"
    resource = MOVIE.resource if movie else SERIES.resource
    field = "movieIds" if movie else "seriesIds"
    raw_ids: object = payload.get(field)
    singular = "movieId" if movie else "seriesId"
    if raw_ids is None and payload.get(singular) is not None:
        raw_ids = [payload[singular]]
    if not isinstance(raw_ids, list) or not raw_ids:
        raise UpstreamError(f"{field} must be a non-empty array", property_name=field)
    targets: list[tuple[LibraryTarget, tuple[str, ...]]] = []
    for raw in cast("Sequence[object]", raw_ids):
        remote_id = integer(raw)
        native = (
            None
            if remote_id is None
            else writes.compat_ids.native_key(surface, resource, remote_id)
        )
        if native is None:
            raise UpstreamError(f"unknown {resource} id: {raw}", property_name=field)
        owner, _, key = native.partition("/")
        target = LibraryTarget(owner, key)
        items = (
            _record_items(writes.library.movie_record(target))
            if movie
            else _series_search_items(writes, writes.library.tv_record(target))
        )
        targets.append((target, items))
    return targets


def _series_search_items(writes: CompatWrites, record: TvRecord) -> tuple[str, ...]:
    """What Sonarr's ``SeriesSearchCommand`` searches: the monitored episodes.

    ``SeriesSearchService.Execute`` skips every unmonitored season and runs
    ``SeasonSearch(..., missingOnly: false, monitoredOnly: true, ...)`` for the
    rest, whose ``MonitoredEpisodeSpecification`` refuses an unmonitored
    episode, and every episode of an unmonitored series, whatever triggered
    the command. A season is monitored here when any of its episodes is (see
    ``compat.library._seasons``), so that is every monitored episode of a
    monitored series, with or without a file. Upstream's fallback for
    a series with no monitored season searches monitored episodes only, which
    are then none, so it adds nothing. Radarr's ``MoviesSearch`` posted
    through the API is a manual command and searches the movie whatever its
    flag, so movies keep every edition.
    """

    details = writes.details.get(record.target)
    if details is not None and not details.monitored:
        return ()
    flags = writes.details.monitored_items(record.target)
    return tuple(
        episode.item.key for episode in record.episodes if flags.get(episode.item.key, False)
    )


def _job_payload(job: Job) -> dict[str, object]:
    status = {
        JobState.QUEUED: "queued",
        JobState.RUNNING: "started",
        JobState.COMPLETED: "completed",
        JobState.FAILED: "failed",
    }[job.state]
    return {
        "body": dict(job.request),
        "clientUserAgent": "",
        "commandName": job.kind,
        "duration": None
        if job.started is None
        else str((job.ended or datetime.now(UTC)) - job.started),
        "ended": _time(job.ended),
        "exception": job.message if job.state is JobState.FAILED else "",
        "id": job.id,
        "lastExecutionTime": _time(job.ended),
        "message": job.message,
        "name": job.kind,
        "priority": "normal",
        "queued": _time(job.created),
        "result": dict(job.result),
        "sendUpdatesToClient": True,
        "started": _time(job.started),
        "stateChangeTime": _time(job.ended or job.started or job.created),
        "status": status,
        "trigger": "manual",
        "updateScheduledTask": False,
    }


def _history_page(writes: CompatWrites, surface: str, request: Request) -> dict[str, object]:
    """One page of history, reading what that page is about together."""

    return _page(
        request,
        writes.acquisitions.history(),
        lambda transitions: _history_payloads(writes, surface, transitions),
    )


def _page[T](
    request: Request,
    records: Sequence[T],
    project: Callable[[Sequence[T]], list[dict[str, object]]],
) -> dict[str, object]:
    try:
        page = max(1, int(request.query_params.get("page", "1")))
        size = max(1, int(request.query_params.get("pageSize", "20")))
    except ValueError:
        raise UpstreamError("page and pageSize must be integers") from None
    start = (page - 1) * size
    return {
        "page": page,
        "pageSize": size,
        "sortDirection": "default",
        "sortKey": "",
        "totalRecords": len(records),
        "records": project(records[start : start + size]),
    }


def _history_payloads(
    writes: CompatWrites, surface: str, transitions: Sequence[AcquisitionTransition]
) -> list[dict[str, object]]:
    shown = {transition.acquisition_id for transition in transitions}
    # Records first: an entry removed between the two reads is in one of them.
    # No row shows rejections, which outnumber acquisitions by far.
    records = writes.acquisitions.records(shown, rejections=False)
    removed = writes.acquisitions.removed(shown)
    # Upstream's history row keeps its own title and release, so an entry
    # removed from the queue still answers with what it was about.
    subjects: dict[str, AcquisitionRecord | RemovedEntry] = {**removed, **records}
    target_ids = writes.compat_ids.remote_ids(
        surface,
        MOVIE.resource if surface == MOVIE.surface else SERIES.resource,
        {_native_target(subject) for subject in subjects.values()},
    )
    return [
        _history_payload(
            surface,
            transition,
            records.get(transition.acquisition_id),
            subjects.get(transition.acquisition_id),
            target_ids,
        )
        for transition in transitions
    ]


def _native_target(subject: AcquisitionRecord | RemovedEntry) -> str:
    return native_target_key(subject.target.owner, subject.target.key)


def _history_payload(
    surface: str,
    transition: AcquisitionTransition,
    record: AcquisitionRecord | None,
    subject: AcquisitionRecord | RemovedEntry | None,
    target_ids: Mapping[str, int],
) -> dict[str, object]:
    target_id = 0 if subject is None else target_ids.get(_native_target(subject), 0)
    common: dict[str, object] = {
        "customFormatScore": 0 if subject is None else subject.format_score,
        "customFormats": [] if record is None else list(record.matched_formats),
        "data": {"acquisitionId": transition.acquisition_id},
        "date": _time(transition.recorded),
        "downloadId": "" if record is None else record.handle or "",
        "eventType": transition.state.value,
        "id": transition.position,
        "languages": [],
        "quality": {},
        "qualityCutoffNotMet": False,
        "sourceTitle": "" if subject is None else subject.query,
    }
    if surface == MOVIE.surface:
        common.update({"movie": {}, "movieId": target_id})
    else:
        common.update({"episode": {}, "episodeId": 0, "series": {}, "seriesId": target_id})
    return common


def _put_id(request: Request, payload: Mapping[str, Any]) -> int:
    """The resource a PUT addresses, by upstream's own rule.

    ``RestController.OnActionExecuting`` keeps the body's ``id`` and falls back
    to the route's only when the body says 0, so ``PUT /movie`` with the id in
    the body and ``PUT /movie/{id}`` are the same request. No id at all is 0,
    which upstream's PutValidator refuses.
    """

    body = integer(payload.get("id"))
    if body:
        resolved = body
    elif request.path_params.get("remote_id") is None:
        resolved = 0
    else:
        resolved = _path_id(request, "remote_id")
    if resolved <= 0:
        # The id then fails upstream's `PutValidator.RuleFor(r => r.Id).ValidId()`.
        raise UpstreamError(
            "'Id' must be greater than '0'.", property_name="Id", code="GreaterThanValidator"
        )
    return resolved


def _path_id(request: Request, name: str) -> int:
    try:
        return int(request.path_params[name])
    except (KeyError, TypeError, ValueError):
        raise UpstreamError(f"{name} must be an integer") from None


def _time(value: datetime | None) -> str:
    return "" if value is None else value.astimezone(UTC).isoformat().replace("+00:00", "Z")
