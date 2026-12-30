"""Compatibility blocklist and queue removal (ADR-0046 Decision 9).

Mirrors Sonarr 4.0.19.2979 and Radarr 6.3.0.10514: ``GET blocklist`` pages
with upstream's defaults and sort keys, the two ``DELETE`` routes answer an
empty 200 and ``{}``, Radarr adds ``GET blocklist/movie``, and queue removal
takes ``removeFromClient``/``blocklist``/``skipRedownload``/``changeCategory``
with upstream's defaults. Entries are created only by queue removal, as
upstream has no route that creates one.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC
from typing import Any, Protocol, cast

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from solarr.acquisition.blocklist import NOT_QUEUED, BlocklistEntry, BlocklistService
from solarr.acquisition.service import AcquisitionService
from solarr.imports.removal import AcquisitionRemoval
from solarr.plugins.indexers import IndexerService
from solarr.queue import ImportUnfinishedError
from solarr.storage.acquisitions import SupersededAcquisitionError
from solarr.storage.projection import EPISODE, MOVIE, SERIES, native_item_key, native_target_key
from solarr_parser import Revision, parse

from .kernel import SURFACES, Authenticate, UpstreamError, answer, bare, document, guarded, integer
from .library import UNKNOWN_QUALITY
from .library_reads import LibraryReads, _movie, _movies, _series, _series_by_id
from .qualities import row as quality_row
from .qualities import surface_quality_id
from .queue import acquisition_ids, queued_target_id

__all__ = ["CompatBlocklist", "routes"]

_TRUE = frozenset({"true", "1"})
_FALSE = frozenset({"false", "0"})
# DownloadProtocol binds by name or by number, case-insensitively.
_PROTOCOLS: Mapping[str, str] = {
    "unknown": "unknown",
    "0": "unknown",
    "usenet": "usenet",
    "1": "usenet",
    "torrent": "torrent",
    "2": "torrent",
}
_BY_TITLE = frozenset({"series.sortTitle", "movieMetadata.sortTitle"})
_SORT_KEYS: Mapping[str, frozenset[str]] = {
    SERIES.surface: frozenset({"date", "indexer", "series.sortTitle", "sourceTitle"}),
    MOVIE.surface: frozenset(
        {"date", "indexer", "languages", "movieMetadata.sortTitle", "quality", "sourceTitle"}
    ),
}


class CompatBlocklist(LibraryReads, Protocol):
    acquisitions: AcquisitionService
    acquisition_removal: AcquisitionRemoval
    blocklist: BlocklistService
    indexers: IndexerService


Resolve = Callable[[Request], CompatBlocklist]


def routes(resolve: Resolve, authenticate: Authenticate) -> list[Route]:
    built: list[Route] = []
    for surface in SURFACES:

        async def listed(request: Request, surface: str = surface) -> Response:
            payload = await run_in_threadpool(_paged, resolve(request), surface, request)
            return answer(surface, payload)

        async def remove_one(request: Request, surface: str = surface) -> Response:
            entry_id = request.path_params["entry_id"]
            await run_in_threadpool(_unblock, resolve(request), surface, (int(entry_id),))
            return Response(status_code=200)

        async def remove_bulk(request: Request, surface: str = surface) -> Response:
            ids = _ids(await document(request))
            await run_in_threadpool(_unblock, resolve(request), surface, ids)
            return answer(surface, {})

        async def dequeue_one(request: Request, surface: str = surface) -> Response:
            options = _queue_options(request)
            writes = resolve(request)
            queue_id = int(request.path_params["queue_id"])
            (acquisition_id,) = await run_in_threadpool(
                acquisition_ids, writes.acquisitions, (queue_id,)
            )
            found = await run_in_threadpool(_dequeue, writes, surface, acquisition_id, options)
            return Response(status_code=200) if found else bare(surface, 404)

        async def dequeue_bulk(request: Request, surface: str = surface) -> Response:
            options = _queue_options(request)
            ids = _ids(await document(request))
            writes = resolve(request)
            # One download's episode rows are one removal, as upstream's
            # `DistinctBy(DownloadId)` makes them.
            for acquisition_id in await run_in_threadpool(
                acquisition_ids, writes.acquisitions, ids
            ):
                # Unknown ids in a bulk removal are skipped, as upstream does;
                # one entry's failed removal does not stop the others.
                with contextlib.suppress(UpstreamError):
                    await run_in_threadpool(_dequeue, writes, surface, acquisition_id, options)
            return answer(surface, {})

        prefix = f"/{surface}/api/v3"
        built.extend(
            (
                Route(f"{prefix}/blocklist", guarded(authenticate, listed), methods=["GET"]),
                Route(
                    f"{prefix}/blocklist/bulk",
                    guarded(authenticate, remove_bulk),
                    methods=["DELETE"],
                ),
                Route(
                    f"{prefix}/blocklist/{{entry_id:int}}",
                    guarded(authenticate, remove_one),
                    methods=["DELETE"],
                ),
                Route(
                    f"{prefix}/queue/bulk", guarded(authenticate, dequeue_bulk), methods=["DELETE"]
                ),
                Route(
                    f"{prefix}/queue/{{queue_id:int}}",
                    guarded(authenticate, dequeue_one),
                    methods=["DELETE"],
                ),
            )
        )

    async def movie_entries(request: Request) -> Response:
        payload = await run_in_threadpool(_movie_entries, resolve(request), request)
        return answer(MOVIE.surface, payload)

    built.append(
        Route(
            f"/{MOVIE.surface}/api/v3/blocklist/movie",
            guarded(authenticate, movie_entries),
            methods=["GET"],
        )
    )
    return built


def _flag(request: Request, name: str, default: bool) -> bool:
    raw = request.query_params.get(name)
    if raw is None or raw == "":
        return default
    value = raw.casefold()
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise UpstreamError(f"{name} must be a boolean", property_name=name)


def _queue_options(request: Request) -> tuple[bool, bool, bool]:
    # ``changeCategory`` is read for validation only: Solarr has no
    # post-import category, so without removal the transfer is left alone.
    _flag(request, "changeCategory", False)
    return (
        _flag(request, "removeFromClient", True),
        _flag(request, "blocklist", False),
        _flag(request, "skipRedownload", False),
    )


def _ids(payload: Mapping[str, Any]) -> tuple[int, ...]:
    raw = payload.get("ids")
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise UpstreamError("ids must be an array of integers", property_name="ids")
    values = tuple(integer(value) for value in cast("Sequence[object]", raw))
    if any(value is None for value in values):
        raise UpstreamError("ids must be an array of integers", property_name="ids")
    return cast("tuple[int, ...]", values)


def _dequeue(
    writes: CompatBlocklist, surface: str, queue_id: str, options: tuple[bool, bool, bool]
) -> bool:
    """One upstream queue removal; False when no live entry of this surface's
    queue has the id.

    Upstream stops tracking the entry whatever the flags say, so the record is
    always forgotten. ``blocklist`` blocks its release first ("Manually marked
    as failed") and, unless ``skipRedownload``, searches the same items again;
    a busy or failed search is not the removal's failure, as upstream's queued
    redownload command is not.
    """

    remove_from_client, blocklist, skip_redownload = options
    try:
        record = writes.acquisitions.get(queue_id)
    except LookupError:
        return False
    if record.superseded_by is not None:
        # Aliases are not queue entries (ADR-0044 Decision 6).
        return False
    if queued_target_id(writes, surface, record.target) is None:
        return False
    # Imported and failed entries have left upstream's queue: both paths below
    # refuse them as read under the transfer's lock, which an import holds
    # while it commits.
    if blocklist and record.release is not None:
        outcome = writes.blocklist.mark_failed(
            queue_id, remove_from_client=remove_from_client, search=not skip_redownload
        )
        if outcome.error == NOT_QUEUED:
            return False
        if outcome.error:
            # Still queued, so not an unknown id.
            raise UpstreamError(outcome.error)
        if outcome.removal_error:
            # Blocked but still queued: not an unknown id, so not a 404.
            raise UpstreamError(
                f"queue entry was blocklisted but not removed: {outcome.removal_error}"
            )
        return outcome.removal is not None
    return _forget(writes, queue_id, remove_from_client)


def _forget(writes: CompatBlocklist, queue_id: str, remove_from_client: bool) -> bool:
    try:
        writes.acquisition_removal.remove(
            queue_id,
            delete_data=remove_from_client,
            notify_client=remove_from_client,
            queued_only=True,
        )
    except (LookupError, SupersededAcquisitionError):
        return False
    except ImportUnfinishedError as error:
        # Still queued, so not an unknown id.
        raise UpstreamError(str(error)) from None
    return True


def _unblock(writes: CompatBlocklist, surface: str, ids: Sequence[int]) -> None:
    # Only this surface's entries: the other surface's ids are not upstream's
    # ids here, and upstream deletes an id it does not have without complaint.
    visible = {entry.id for entry, _ in _visible(writes, surface)}
    wanted = [str(value) for value in ids if str(value) in visible]
    if wanted:
        writes.blocklist.unblock(wanted)


def _visible(writes: CompatBlocklist, surface: str) -> list[tuple[BlocklistEntry, int]]:
    """Entries whose target this surface projects, with that target's id."""

    projection = MOVIE if surface == MOVIE.surface else SERIES
    entries: list[tuple[BlocklistEntry, int]] = []
    for entry in writes.blocklist.list():
        remote_id = writes.compat_ids.remote_id(
            projection.surface,
            projection.resource,
            native_target_key(entry.target.owner, entry.target.key),
        )
        if remote_id is not None:
            entries.append((entry, remote_id))
    return entries


def _paged(writes: CompatBlocklist, surface: str, request: Request) -> dict[str, object]:
    try:
        page = max(1, int(request.query_params.get("page", "1")))
        size = max(1, int(request.query_params.get("pageSize", "10")))
    except ValueError:
        raise UpstreamError("page and pageSize must be integers") from None
    id_field = "movieIds" if surface == MOVIE.surface else "seriesIds"
    try:
        target_ids = {int(value) for value in request.query_params.getlist(id_field)}
    except ValueError:
        raise UpstreamError(f"{id_field} must be integers", property_name=id_field) from None
    protocols: set[str] = set()
    for value in request.query_params.getlist("protocols"):
        protocol = _PROTOCOLS.get(value.casefold())
        if protocol is None:
            raise UpstreamError(f"unknown protocol: {value!r}", property_name="protocols")
        protocols.add(protocol)
    names = _indexer_names(writes)
    rows = [
        _resource(writes, surface, entry, remote_id, None, names)
        for entry, remote_id in _visible(writes, surface)
        if (not target_ids or remote_id in target_ids)
        and (not protocols or _protocol(entry) in protocols)
    ]
    sort_key = request.query_params.get("sortKey") or "date"
    if sort_key not in _SORT_KEYS[surface]:
        sort_key = "date"
    raw_direction = (request.query_params.get("sortDirection") or "").casefold()
    direction = "ascending" if raw_direction in {"ascending", "asc"} else "descending"
    start = (page - 1) * size
    if sort_key in _BY_TITLE:
        # Ordering by title needs every entry's title before the page is
        # known, so the parents are read as one list.
        _attach(rows, surface, _Parents(writes, surface, listed=True))
    rows.sort(key=lambda row: _sort_value(row, sort_key), reverse=direction == "descending")
    records = rows[start : start + size]
    if sort_key not in _BY_TITLE:
        _attach(records, surface, _Parents(writes, surface))
    return {
        "page": page,
        "pageSize": size,
        "sortKey": sort_key,
        "sortDirection": direction,
        "totalRecords": len(rows),
        "records": records,
    }


def _movie_entries(writes: CompatBlocklist, request: Request) -> list[dict[str, object]]:
    try:
        movie_id = int(request.query_params.get("movieId", ""))
    except ValueError:
        raise UpstreamError("movieId must be an integer", property_name="movieId") from None
    parents = _Parents(writes, MOVIE.surface)
    names = _indexer_names(writes)
    return [
        _resource(writes, MOVIE.surface, entry, remote_id, parents.get(remote_id), names)
        for entry, remote_id in _visible(writes, MOVIE.surface)
        if remote_id == movie_id
    ]


class _Parents:
    """The movie or series resources entries name, each built once.

    A title is read alone the first time an entry asks for it, so a page of
    ten entries reads at most ten titles rather than building every title's
    resource in the library. ``listed`` reads them all as one list instead,
    for an answer that needs every entry's title.
    """

    def __init__(self, writes: CompatBlocklist, surface: str, *, listed: bool = False) -> None:
        self._writes = writes
        self._movie = surface == MOVIE.surface
        self._built: dict[int, dict[str, object] | None] = {}
        if listed:
            values = _movies(writes) if self._movie else _series(writes)
            self._built = {cast(int, value["id"]): value for value in values}
            self._complete = True
        else:
            self._complete = False

    def get(self, remote_id: int) -> dict[str, object] | None:
        if remote_id not in self._built and not self._complete:
            read = _movie if self._movie else _series_by_id
            self._built[remote_id] = read(self._writes, remote_id)
        return self._built.get(remote_id)


def _attach(rows: Sequence[dict[str, object]], surface: str, parents: _Parents) -> None:
    """Fill each row's parent in place, where :func:`_resource` left it empty."""

    field, id_field = ("movie", "movieId") if surface == MOVIE.surface else ("series", "seriesId")
    for row in rows:
        row[field] = parents.get(cast(int, row[id_field])) or {}


def _indexer_names(writes: CompatBlocklist) -> dict[str, str]:
    """Each configured indexer's display name by its native key.

    Upstream's ``BlocklistResource.indexer`` is the indexer's name, as the
    release reported it. An entry whose indexer has since been removed keeps
    its key, the only name it still has.
    """

    return {status.instance.key: status.instance.name for status in writes.indexers.list()}


def _protocol(entry: BlocklistEntry) -> str:
    value = entry.release.protocol.casefold()
    return value if value in {"usenet", "torrent"} else "unknown"


def _sort_value(row: Mapping[str, object], key: str) -> str:
    if key == "series.sortTitle":
        return str(cast("Mapping[str, object]", row.get("series") or {}).get("sortTitle", ""))
    if key == "movieMetadata.sortTitle":
        return str(cast("Mapping[str, object]", row.get("movie") or {}).get("sortTitle", ""))
    if key == "quality":
        quality = cast("Mapping[str, object]", row["quality"])
        return str(cast("Mapping[str, object]", quality["quality"]).get("name", ""))
    if key == "languages":
        return ""
    return str(row.get(key) or "")


def _resource(
    writes: CompatBlocklist,
    surface: str,
    entry: BlocklistEntry,
    remote_id: int,
    parent: dict[str, object] | None,
    indexer_names: Mapping[str, str],
) -> dict[str, object]:
    interpretation = parse(entry.release.title)
    revision = interpretation.quality.revision if interpretation is not None else Revision()
    quality_id = (
        None
        if entry.quality is None
        else surface_quality_id(writes.profiles.registry, surface, entry.quality)
    )
    quality_entry = None if quality_id is None else quality_row(surface, quality_id)
    common: dict[str, object] = {
        "id": int(entry.id),
        "sourceTitle": entry.release.title,
        "languages": [],
        "quality": {
            "quality": dict(UNKNOWN_QUALITY if quality_entry is None else quality_entry.quality),
            "revision": {
                "version": revision.version,
                "real": revision.real,
                "isRepack": revision.is_repack,
            },
        },
        "customFormats": [],
        "date": entry.created.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "protocol": _protocol(entry),
        "indexer": ""
        if entry.release.indexer is None
        else indexer_names.get(entry.release.indexer, entry.release.indexer),
        "message": entry.reason,
    }
    if surface == MOVIE.surface:
        common.update({"movieId": remote_id, "movie": parent or {}})
    else:
        native = native_target_key(entry.target.owner, entry.target.key)
        episode_ids = [
            value
            for value in (
                writes.compat_ids.remote_id(
                    EPISODE.surface, EPISODE.resource, native_item_key(native, item_key)
                )
                for item_key in entry.item_keys
            )
            if value is not None
        ]
        common.update({"seriesId": remote_id, "episodeIds": episode_ids, "series": parent or {}})
    return common
