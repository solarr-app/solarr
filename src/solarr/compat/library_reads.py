"""The library reads Overseerr and Bazarr enumerate, over stored native state.

Phase 2 slice 2.3. This module is the loading half of the slice: it reads the
native library, its host-owned details, its files, and the surface-scoped id
projection, then hands those values to the pure mappers in
``compat/library.py``. It allocates nothing and writes nothing — a compatibility
read that had to write would put a mutation behind every list call (ADR-0025
Decision 4).

Two boundaries are worth naming. Loading touches SQLite and, for root folders,
the filesystem, both synchronously, so every handler runs in a threadpool
rather than on the host's event loop — the same reason ``indexers.py`` does.
And a record with no projection on the addressed surface is simply absent from
that surface's collection (ADR-0025 Decision 6): the projection decides what a
surface can see, so a series never has to be excluded from the Radarr answer by
asking what kind of thing it is.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import lru_cache
from typing import Protocol

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from solarr.acquisition.upgrades import ItemFileService
from solarr.files.records import ItemFile
from solarr.library.media_analysis import MediaAnalysisService
from solarr.library.service import LibraryDetailService, RootFolderService
from solarr.media import LibraryTarget, MovieRecord, TvRecord
from solarr.media.info import MediaFacts
from solarr.media.movie import DEFAULT_MINIMUM_AVAILABILITY, movie_available
from solarr.policy.profiles import QualityProfileService
from solarr.quality.definitions import QualityProfile
from solarr.storage.database import LibraryStore
from solarr.storage.details import TargetDetails
from solarr.storage.metadata import StoredTargetMetadata, TargetMetadataStore
from solarr.storage.projection import (
    EPISODE,
    EPISODE_FILE,
    MOVIE,
    MOVIE_FILE,
    SERIES,
    CompatProjection,
    CompatResourceStore,
    native_item_key,
    native_target_key,
)
from solarr.storage.tags import CompatibilityTagStore
from solarr_parser import parse_release_group
from solarr_plugin_api import EpisodeMetadata

from .kernel import SURFACES, Authenticate, UpstreamError, answer, bare, guarded
from .library import (
    UNKNOWN_QUALITY,
    UNPROJECTED,
    ItemState,
    Placement,
    PresentFile,
    episode_payload,
    movie_payload,
    relative_to,
    root_folder_payload,
    series_payload,
)
from .media_info import media_info_resource
from .metadata import apply_episode_metadata, apply_movie_metadata, apply_series_metadata
from .qualities import quality_ids
from .qualities import row as quality_row

__all__ = ["LibraryReads", "routes"]

# The module owners whose libraries the two surfaces project. Naming them here
# is the same thing the native adapter does when it loads a collection; nothing
# downstream branches on which one a record came from.
_TV_OWNER = "tv"
_MOVIE_OWNER = "movie"

# Upstream's configuration resources are surface-scoped like everything else
# (ADR-0025 Decision 2), and the two a library row points at are at different
# stages. A quality profile is projected onto both surfaces when it is stored
# (`QualityProfileStore.add`), so a library whose profiles were written since
# that landed answers a real `qualityProfileId`; one written before it has no
# projection until something rewrites the profile. Nothing allocates a
# projection until something rewrites the profile. A read that finds no
# projection answers upstream's own "no such id" sentinel rather than allocating
# one, which a read may never do (ADR-0025 Decision 4).
#
# The quality on a file is not projected at all: upstream numbers qualities in
# its own static enum, so the id comes from the generated table (ADR-0028
# Decision 2) rather than from anything this host hands out.
_QUALITY_PROFILE = "qualityprofile"
_ROOT_FOLDER = "rootfolder"

_TRUTHY = frozenset({"true", "1", "yes"})


class LibraryReads(Protocol):
    """The services one library read needs, as the running host exposes them."""

    library: LibraryStore
    root_folders: RootFolderService
    details: LibraryDetailService
    profiles: QualityProfileService
    item_files: ItemFileService
    compat_ids: CompatResourceStore
    target_metadata: TargetMetadataStore
    compat_tags: CompatibilityTagStore
    media_analysis: MediaAnalysisService


Resolve = Callable[[Request], LibraryReads]


def routes(resolve: Resolve, authenticate: Authenticate) -> list[Route]:
    """The library reads, each on the one surface that addresses it."""

    async def root_folders(request: Request, surface: str) -> Response:
        reads = resolve(request)
        return answer(surface, await run_in_threadpool(_root_folders, reads, surface))

    async def series(request: Request) -> Response:
        reads = resolve(request)
        # Sonarr's `AllSeries(int? tvdbId, ...)`: a stated id is
        # `FindByTvdbId`, so the collection is that one series or nothing.
        tvdb_id = _external_id(request, "tvdbId")
        return answer(SERIES.surface, await run_in_threadpool(_series, reads, tvdb_id))

    async def series_by_id(request: Request) -> Response:
        reads = resolve(request)
        remote_id = int(request.path_params["remote_id"])
        payload = await run_in_threadpool(_series_by_id, reads, remote_id)
        return bare(SERIES.surface, 404) if payload is None else answer(SERIES.surface, payload)

    async def episodes(request: Request) -> Response:
        wanted = request.query_params.get("seriesId")
        if wanted is None:
            # Upstream refuses to enumerate every episode it has; Bazarr always
            # asks per series.
            raise UpstreamError("seriesId or episodeIds must be provided", property_name="seriesId")
        include_file = (request.query_params.get("includeEpisodeFile") or "").lower() in _TRUTHY
        reads = resolve(request)
        try:
            series_id = int(wanted)
        except ValueError:
            raise UpstreamError("seriesId must be an integer", property_name="seriesId") from None
        return answer(
            EPISODE.surface,
            await run_in_threadpool(_episodes, reads, series_id, include_file),
        )

    async def episode(request: Request) -> Response:
        reads = resolve(request)
        remote_id = int(request.path_params["remote_id"])
        payload = await run_in_threadpool(_episode, reads, remote_id)
        return bare(EPISODE.surface, 404) if payload is None else answer(EPISODE.surface, payload)

    async def movies(request: Request) -> Response:
        reads = resolve(request)
        # Radarr's `AllMovie(int? tmdbId, bool excludeLocalCovers, ...)`: a
        # stated id is `FindByTmdbId`. Covers are never local here, so
        # `excludeLocalCovers` has nothing to exclude.
        tmdb_id = _external_id(request, "tmdbId")
        return answer(MOVIE.surface, await run_in_threadpool(_movies, reads, tmdb_id))

    async def movie(request: Request) -> Response:
        reads = resolve(request)
        remote_id = int(request.path_params["remote_id"])
        payload = await run_in_threadpool(_movie, reads, remote_id)
        return bare(MOVIE.surface, 404) if payload is None else answer(MOVIE.surface, payload)

    built: list[Route] = []
    for surface in SURFACES:

        async def folders(request: Request, surface: str = surface) -> Response:
            return await root_folders(request, surface)

        built.append(
            Route(
                f"/{surface}/api/v3/{_ROOT_FOLDER}",
                guarded(authenticate, folders),
                methods=["GET"],
            )
        )
    built.append(
        Route(
            f"/{SERIES.surface}/api/v3/{SERIES.resource}",
            guarded(authenticate, series),
            methods=["GET"],
        )
    )
    built.append(
        Route(
            f"/{SERIES.surface}/api/v3/{SERIES.resource}/{{remote_id:int}}",
            guarded(authenticate, series_by_id),
            methods=["GET"],
        )
    )
    built.append(
        Route(
            f"/{EPISODE.surface}/api/v3/{EPISODE.resource}",
            guarded(authenticate, episodes),
            methods=["GET"],
        )
    )
    built.append(
        Route(
            f"/{EPISODE.surface}/api/v3/{EPISODE.resource}/{{remote_id:int}}",
            guarded(authenticate, episode),
            methods=["GET"],
        )
    )
    built.append(
        Route(
            f"/{MOVIE.surface}/api/v3/{MOVIE.resource}",
            guarded(authenticate, movies),
            methods=["GET"],
        )
    )
    built.append(
        Route(
            f"/{MOVIE.surface}/api/v3/{MOVIE.resource}/{{remote_id:int}}",
            guarded(authenticate, movie),
            methods=["GET"],
        )
    )
    return built


def _external_id(request: Request, name: str) -> int | None:
    raw = request.query_params.get(name)
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        raise UpstreamError(f"The value '{raw}' is not valid.", property_name=name) from None


def _root_folders(reads: LibraryReads, surface: str) -> list[dict[str, object]]:
    rows: list[tuple[int, dict[str, object]]] = []
    for folder in reads.root_folders.list():
        remote_id = reads.compat_ids.remote_id(surface, _ROOT_FOLDER, folder.key)
        if remote_id is None:
            continue
        accessible, free_space = _disk(folder.path)
        rows.append(
            (
                remote_id,
                root_folder_payload(
                    remote_id=remote_id,
                    path=folder.path,
                    accessible=accessible,
                    free_space=free_space,
                ),
            )
        )
    return [row for _, row in sorted(rows, key=lambda entry: entry[0])]


def _disk(path: str) -> tuple[bool, int]:
    """Whether this host can read the directory, and how much room it has left.

    Both answers are about the machine Solarr is running on. A path that is not
    there, or not readable, is not accessible and reports no free space rather
    than an error — upstream answers a root folder that has gone missing the
    same way, which is how a user finds out their mount dropped.
    """

    if not os.path.isdir(path) or not os.access(path, os.R_OK):
        return False, 0
    try:
        return True, shutil.disk_usage(path).free
    except OSError:
        return True, 0


@dataclass(frozen=True, slots=True)
class _Facts:
    """The host facts the rows of one read are built from, loaded up front.

    A list loads each kind of fact once for the whole library, so it costs a
    fixed number of statements however many titles and items it answers; a single-title read loads
    the same facts for that title alone,
    so it costs what one title costs. Both build their rows from
    these mappings through the same code, which is what keeps the list's row
    and the single read's body identical.
    """

    #: Projected target key → the target's surface id.
    target_ids: Mapping[str, int]
    details: Mapping[LibraryTarget, TargetDetails]
    monitored: Mapping[LibraryTarget, Mapping[str, bool]]
    files: Mapping[LibraryTarget, Mapping[str, ItemFile]]
    #: Projected item key → the item's surface id, and its file's.
    item_ids: Mapping[str, int]
    file_ids: Mapping[str, int]
    #: Root folder key → its path.
    root_paths: Mapping[str, str]
    profiles: Mapping[LibraryTarget, QualityProfile]
    #: Profile key → its surface id.
    profile_ids: Mapping[str, int]
    tags: Mapping[LibraryTarget, tuple[int, ...]]
    metadata: Mapping[LibraryTarget, StoredTargetMetadata]
    #: Native quality definition id → the file projection surface's quality id.
    qualities: Mapping[str, int]
    #: File path → what ffprobe read from it (ADR-0070), where it was read.
    media: Mapping[str, MediaFacts]


def _library_facts(
    reads: LibraryReads,
    targets: Sequence[LibraryTarget],
    target_projection: CompatProjection,
    item_projection: CompatProjection | None,
    file_projection: CompatProjection,
    owner: str,
    *,
    include_media: bool = True,
) -> _Facts:
    """Every fact a list of ``targets`` answers, each kind read once."""

    surface = target_projection.surface
    present = reads.item_files.present(owner)
    return _Facts(
        target_ids=reads.compat_ids.all_remote_ids(surface, target_projection.resource),
        details=reads.details.all_details(owner),
        monitored=reads.details.all_monitored_items(owner),
        files=present,
        item_ids=(
            {}
            if item_projection is None
            else reads.compat_ids.all_remote_ids(item_projection.surface, item_projection.resource)
        ),
        file_ids=reads.compat_ids.all_remote_ids(file_projection.surface, file_projection.resource),
        root_paths={folder.key: folder.path for folder in reads.root_folders.list()},
        profiles=reads.profiles.effective_profiles(targets),
        profile_ids=reads.compat_ids.all_remote_ids(surface, _QUALITY_PROFILE),
        tags=reads.compat_tags.assigned_remote_ids_by_target(surface),
        metadata=reads.target_metadata.for_owner(owner),
        qualities=quality_ids(reads.profiles.registry, file_projection.surface),
        media=_media(reads, (f.path for files in present.values() for f in files.values()))
        if include_media
        else {},
    )


def _target_facts(
    reads: LibraryReads,
    target: LibraryTarget,
    native: str,
    item_keys: Sequence[str],
    target_projection: CompatProjection,
    item_projection: CompatProjection | None,
    file_projection: CompatProjection,
    remote_id: int | None = None,
    *,
    placement: bool = True,
    include_media: bool = True,
) -> _Facts:
    """The facts one title's rows answer, read for that title alone.

    ``remote_id`` is the title's surface id when the caller already resolved
    it; otherwise it is read here. Two queries serve the title's items rather
    than two per item: a series of eighty episodes is one list of monitored
    flags and one list of files. Without ``placement`` the facts only the
    title's own row answers — its root folder, profile and tags — are not
    read, for a read that answers its items alone.
    """

    surface = target_projection.surface
    if remote_id is None:
        remote_id = reads.compat_ids.remote_id(surface, target_projection.resource, native)
    details = reads.details.get(target)
    files = {item.item_key: item for item in reads.item_files.list(target)}
    projected = {key: native_item_key(native, key) for key in item_keys}
    root_paths: dict[str, str] = {}
    profiles: dict[LibraryTarget, QualityProfile] = {}
    profile_ids: dict[str, int] = {}
    tags: dict[LibraryTarget, tuple[int, ...]] = {}
    if placement:
        if details is not None and details.root_folder:
            with suppress(LookupError):
                root_paths[details.root_folder] = reads.root_folders.get(details.root_folder).path
        profile = profiles[target] = reads.profiles.effective(target)
        profile_id = reads.compat_ids.remote_id(surface, _QUALITY_PROFILE, profile.key)
        if profile_id is not None:
            profile_ids[profile.key] = profile_id
        tags[target] = reads.compat_tags.assigned_remote_ids(surface, target)
    metadata = reads.target_metadata.get(target)
    return _Facts(
        target_ids={} if remote_id is None else {native: remote_id},
        details={} if details is None else {target: details},
        monitored={target: reads.details.monitored_items(target)},
        files={target: files},
        item_ids=(
            {}
            if item_projection is None
            else reads.compat_ids.remote_ids(
                item_projection.surface, item_projection.resource, projected.values()
            )
        ),
        file_ids=reads.compat_ids.remote_ids(
            file_projection.surface,
            file_projection.resource,
            (projected_key for key, projected_key in projected.items() if key in files),
        ),
        root_paths=root_paths,
        profiles=profiles,
        profile_ids=profile_ids,
        tags=tags,
        metadata={} if metadata is None else {target: metadata},
        qualities=quality_ids(reads.profiles.registry, file_projection.surface),
        media=_media(reads, (item_file.path for item_file in files.values()))
        if include_media
        else {},
    )


def _series(reads: LibraryReads, tvdb_id: int | None = None) -> list[dict[str, object]]:
    today = datetime.now(UTC).date()
    listed: Iterable[tuple[TvRecord, _Facts]]
    if tvdb_id is None:
        records = reads.library.tv_records(_TV_OWNER)
        facts = _library_facts(
            reads,
            [record.target for record in records],
            SERIES,
            EPISODE,
            EPISODE_FILE,
            _TV_OWNER,
            include_media=False,
        )
        listed = ((record, facts) for record in records)
    else:
        # A stated id reads only the series it names, not the library.
        listed = []
        for key in reads.library.tv_keys_by_tvdb(_TV_OWNER, tvdb_id):
            native = native_target_key(_TV_OWNER, key)
            # A series removed since its key was read is simply not listed.
            if (record := _tv_record(reads, native)) is not None:
                listed.append((record, _series_facts(reads, record, native)))
    rows: list[tuple[int, dict[str, object]]] = []
    for record, facts in listed:
        native = native_target_key(record.target.owner, record.target.key)
        remote_id = facts.target_ids.get(native)
        if remote_id is None:
            continue
        rows.append((remote_id, _series_row(facts, record, native, remote_id, today)))
    return [row for _, row in sorted(rows, key=lambda entry: entry[0])]


def _series_facts(
    reads: LibraryReads,
    record: TvRecord,
    native: str,
    remote_id: int | None = None,
    *,
    placement: bool = True,
    include_media: bool = False,
) -> _Facts:
    return _target_facts(
        reads,
        record.target,
        native,
        [episode.item.key for episode in record.episodes],
        SERIES,
        EPISODE,
        EPISODE_FILE,
        remote_id,
        placement=placement,
        include_media=include_media,
    )


def _series_row(
    facts: _Facts,
    record: TvRecord,
    native: str,
    remote_id: int,
    today: date,
) -> dict[str, object]:
    """One series resource; the list and the single read answer the same body."""

    details = _target_details(facts, record.target)
    states = _item_states(
        facts,
        record.target,
        native,
        [episode.item.key for episode in record.episodes],
        EPISODE_FILE,
        details.path or "",
    )
    payload = series_payload(
        record,
        remote_id=remote_id,
        placement=_placement(facts, details),
        items=states,
        today=today,
        tags=facts.tags.get(record.target, ()),
    )
    if (stored := facts.metadata.get(record.target)) is not None:
        apply_series_metadata(payload, stored.result)
    return payload


def _series_by_id(reads: LibraryReads, remote_id: int) -> dict[str, object] | None:
    """One series by its surface id, reading that series alone.

    The answer is the row ``_series`` lists for the same id: the projection
    names the target, and only a target the list would show — one the TV
    owner holds — is answered.
    """

    native = reads.compat_ids.native_key(SERIES.surface, SERIES.resource, remote_id)
    if native is None:
        return None
    record = _tv_record(reads, native)
    if record is None:
        return None
    facts = _series_facts(reads, record, native, remote_id)
    return _series_row(facts, record, native, remote_id, datetime.now(UTC).date())


def _episodes(reads: LibraryReads, series_id: int, include_file: bool) -> list[dict[str, object]]:
    native = reads.compat_ids.native_key(SERIES.surface, SERIES.resource, series_id)
    if native is None:
        # An id no live series answers to is an empty collection, not a
        # failure: upstream lists the episodes of a series it does not have the
        # same way.
        return []
    record = _tv_record(reads, native)
    if record is None:
        return []
    facts = _series_facts(
        reads, record, native, series_id, placement=False, include_media=include_file
    )
    states = _item_states(
        facts,
        record.target,
        native,
        [episode.item.key for episode in record.episodes],
        EPISODE_FILE,
        _target_details(facts, record.target).path or "",
    )
    # The stored catalog is read and indexed once for the whole series, not
    # once per episode. The first listing of a (season, number) wins, as the
    # per-episode search it replaces did.
    stored = facts.metadata.get(record.target)
    listed: dict[tuple[int, int], EpisodeMetadata] = {}
    if stored is not None:
        for candidate in stored.result.episodes:
            listed.setdefault((candidate.season, candidate.number), candidate)
    rows: list[tuple[int, dict[str, object]]] = []
    scene = {entry.episode: entry for entry in record.scene_numbers or ()}
    for episode in record.episodes:
        state = states.get(episode.item.key, ItemState())
        if state.remote_id == UNPROJECTED:
            continue
        payload = episode_payload(
            episode,
            series_id=series_id,
            season_number=episode.season,
            state=state,
            include_file=include_file,
            scene=scene.get(episode.item.key),
        )
        if (match := listed.get((episode.season, episode.number))) is not None:
            apply_episode_metadata(payload, match)
        rows.append((state.remote_id, payload))
    return [row for _, row in sorted(rows, key=lambda entry: entry[0])]


def _episode(reads: LibraryReads, remote_id: int) -> dict[str, object] | None:
    native_item = reads.compat_ids.native_key(EPISODE.surface, EPISODE.resource, remote_id)
    located = None if native_item is None else _episode_location(reads, native_item)
    if located is None:
        return None
    record, _ = located
    native = native_target_key(record.target.owner, record.target.key)
    series_id = reads.compat_ids.remote_id(SERIES.surface, SERIES.resource, native)
    if series_id is None:
        return None
    return next(
        (row for row in _episodes(reads, series_id, True) if row.get("id") == remote_id),
        None,
    )


def _episode_location(reads: LibraryReads, native_item: str) -> tuple[TvRecord, str] | None:
    """The held series and episode key a projected episode key names.

    Either key may hold slashes, so each split is tried in turn until one
    names a series the TV owner holds with that episode. A split costs a read
    of one target, never of the library.
    """

    offset = native_item.find("/")
    while (offset := native_item.find("/", offset + 1)) != -1:
        record = _tv_record(reads, native_item[:offset])
        item_key = native_item[offset + 1 :]
        if record is not None and any(episode.item.key == item_key for episode in record.episodes):
            return record, item_key
    return None


def _movies(reads: LibraryReads, tmdb_id: int | None = None) -> list[dict[str, object]]:
    now = datetime.now(UTC)
    today = now.date()
    listed: Iterable[tuple[MovieRecord, _Facts]]
    if tmdb_id is None:
        records = reads.library.movie_records(_MOVIE_OWNER)
        facts = _library_facts(
            reads,
            [record.target for record in records],
            MOVIE,
            None,
            MOVIE_FILE,
            _MOVIE_OWNER,
        )
        listed = ((record, facts) for record in records)
    else:
        listed = []
        for key in reads.library.movie_keys_by_tmdb(_MOVIE_OWNER, tmdb_id):
            native = native_target_key(_MOVIE_OWNER, key)
            if (record := _movie_record(reads, native)) is not None:
                listed.append((record, _movie_facts(reads, record, native)))
    rows: list[tuple[int, dict[str, object]]] = []
    for record, facts in listed:
        native = native_target_key(record.target.owner, record.target.key)
        remote_id = facts.target_ids.get(native)
        if remote_id is None:
            continue
        rows.append((remote_id, _movie_row(facts, record, native, remote_id, now=now, today=today)))
    return [row for _, row in sorted(rows, key=lambda entry: entry[0])]


def _movie_facts(
    reads: LibraryReads, record: MovieRecord, native: str, remote_id: int | None = None
) -> _Facts:
    return _target_facts(
        reads,
        record.target,
        native,
        [edition.item.key for edition in record.editions],
        MOVIE,
        None,
        MOVIE_FILE,
        remote_id,
    )


def _movie_row(
    facts: _Facts,
    record: MovieRecord,
    native: str,
    remote_id: int,
    *,
    now: datetime | None = None,
    today: date | None = None,
) -> dict[str, object]:
    """One movie resource; the list and the single read answer the same body."""

    # A movie is addressed as its target, so its edition items carry no id
    # of their own; only their files do (ADR-0025 Decision 3). The default
    # edition leads because upstream has room for one file per movie, and
    # `movie_payload` nominates the first present file in this order as the
    # one it answers `movieFileId` and `movieFile` for.
    details = _target_details(facts, record.target)
    if facts.files.get(record.target):
        editions = (
            record.editions
            if len(record.editions) <= 1
            else sorted(record.editions, key=lambda edition: not edition.is_default)
        )
        states = _item_states(
            facts,
            record.target,
            native,
            [edition.item.key for edition in editions],
            MOVIE_FILE,
            details.path or "",
        )
        items: Sequence[ItemState] = [
            states.get(edition.item.key, ItemState()) for edition in editions
        ]
    else:
        items = ()
    stored = facts.metadata.get(record.target)
    moment = datetime.now(UTC) if now is None else now
    day = moment.date() if today is None else today
    payload = movie_payload(
        record,
        remote_id=remote_id,
        placement=_placement(facts, details),
        items=items,
        # Radarr's `IsAvailable(AvailabilityDelay)`; Solarr's delay is
        # upstream's default of none (ADR-0060).
        available=movie_available(
            record.minimum_availability or DEFAULT_MINIMUM_AVAILABILITY,
            None if stored is None else stored.result,
            day,
        ),
        tags=facts.tags.get(record.target, ()),
    )
    if stored is not None:
        apply_movie_metadata(payload, stored.result, now=moment)
    return payload


def _movie(reads: LibraryReads, remote_id: int) -> dict[str, object] | None:
    """One movie by its surface id, reading that movie alone."""

    native = reads.compat_ids.native_key(MOVIE.surface, MOVIE.resource, remote_id)
    record = None if native is None else _movie_record(reads, native)
    if native is None or record is None:
        return None
    return _movie_row(_movie_facts(reads, record, native, remote_id), record, native, remote_id)


def _movie_record(reads: LibraryReads, native: str) -> MovieRecord | None:
    """The movie a projected key names, if the movie owner still holds it."""

    owner, _, key = native.partition("/")
    if owner != _MOVIE_OWNER:
        return None
    try:
        return reads.library.movie_record(LibraryTarget(owner, key))
    except LookupError:
        return None


def _tv_record(reads: LibraryReads, native: str) -> TvRecord | None:
    # `native_target_key` joins owner and key with the first slash, and an owner
    # never contains one, so partitioning on the first slash round-trips even
    # for a target key that has slashes of its own. Only the owner whose
    # library the surface lists is answered.
    owner, _, key = native.partition("/")
    if owner != _TV_OWNER:
        return None
    try:
        return reads.library.tv_record(LibraryTarget(owner, key))
    except LookupError:
        return None


def _target_details(facts: _Facts, target: LibraryTarget) -> TargetDetails:
    """One target's stored details, or what an absent row means.

    A target with no stored details row is read as one stored with nothing
    stated about it, which is what ``TargetDetails``' own defaults mean. That
    matters for ``monitored``: the native write path defaults it to true, so
    deciding here that an absent row means false would make the same target
    answer monitored natively and unmonitored on both compat surfaces. The
    default belongs to the native model (ADR-0026 Decision 1), and a read
    projects it rather than inventing a second one.
    """

    return facts.details.get(target) or TargetDetails(target)


def _placement(facts: _Facts, details: TargetDetails) -> Placement:
    # A target pointing at a root folder that has since been removed still has
    # a path of its own; the missing root is not an error the surface can
    # report, so it says nothing about it.
    root_path = facts.root_paths.get(details.root_folder, "") if details.root_folder else ""
    profile = facts.profiles[details.target]
    projected = facts.profile_ids.get(profile.key)
    return Placement(
        path=details.path or "",
        root_folder_path=root_path,
        monitored=details.monitored,
        added=details.added,
        quality_profile_id=UNPROJECTED if projected is None else projected,
        monitor_new_items=details.monitor_new_items,
    )


def _item_states(
    facts: _Facts,
    target: LibraryTarget,
    native: str,
    item_keys: Sequence[str],
    file_projection: CompatProjection,
    root: str,
) -> Mapping[str, ItemState]:
    """Every item of one target, with its flag, its id, and its file.

    The keys come from the target's own record, so the answer covers exactly
    the items the library expands to. ``root`` is the target's own directory,
    which the caller already holds, so the file paths are made relative to it
    without reading its details a second time.
    """

    monitored = facts.monitored.get(target, {})
    files = facts.files.get(target, {})
    states: dict[str, ItemState] = {}
    for key in item_keys:
        projected_key = native_item_key(native, key)
        item_file = files.get(key)
        states[key] = ItemState(
            remote_id=facts.item_ids.get(projected_key, UNPROJECTED),
            monitored=monitored.get(key, False),
            file=(
                None
                if item_file is None
                else _present(
                    facts.media,
                    facts.qualities,
                    file_projection,
                    facts.file_ids.get(projected_key, UNPROJECTED),
                    item_file,
                    root,
                )
            ),
        )
    return states


def _media(reads: LibraryReads, paths: Iterable[str]) -> Mapping[str, MediaFacts]:
    """The stored facts of each path that has them; one read for all of them."""

    return {
        path: facts
        for path, reading in reads.media_analysis.facts(paths).items()
        if (facts := MediaFacts.from_stored(reading.facts_json)) is not None
    }


@lru_cache(maxsize=16384)
def _release_group(release_title: str) -> str:
    return parse_release_group(release_title) or ""


def _present(
    media: Mapping[str, MediaFacts],
    qualities: Mapping[str, int],
    projection: CompatProjection,
    remote_id: int,
    item_file: ItemFile,
    root: str,
) -> PresentFile:
    quality_id = qualities.get(item_file.quality)
    entry = None if quality_id is None else quality_row(projection.surface, quality_id)
    # A file recorded under a definition this surface has no row for — or one the
    # registry no longer defines at all — keeps its file and is answered with
    # upstream's unknown quality. Naming it a neighbouring quality would be worse
    # than saying nothing, because a client would then upgrade away from it.
    quality = UNKNOWN_QUALITY if entry is None else entry.quality
    return PresentFile(
        remote_id=remote_id,
        path=item_file.path,
        relative_path=relative_to(item_file.path, root),
        size=item_file.size or 0,
        release_group=_release_group(item_file.release_title),
        release_title=item_file.release_title,
        quality=quality,
        revision=item_file.revision,
        media_info=(
            {}
            if (facts := media.get(item_file.path)) is None
            else media_info_resource(facts, item_file.release_title, surface=projection.surface)
        ),
    )
