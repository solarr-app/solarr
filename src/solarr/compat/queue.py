"""Compatibility download queue (ADR-0029 amendment 2026-10-11).

Mirrors Sonarr 4.0.19.2979 and Radarr 6.3.0.10514 ``GET queue``. Upstream's
queue is its tracked downloads still in a client: ``DownloadMonitoringService``
drops a download once it is imported, failed or ignored, and the controller
keeps only items whose series or movie it knows unless
``includeUnknownSeriesItems``/``includeUnknownMovieItems`` asks otherwise. Here
that is every live (grabbed) acquisition whose target this surface projects:
a TV acquisition is never on the Radarr queue, nor a movie on Sonarr's, and a
settled acquisition is history, not queue.

Each row's client fields — ``status``, size left, time left and the estimated
completion — come from the download client's own answer, read through the
bounded adapter boundary in parallel, under one deadline for the whole page.
A client that does not answer in time keeps its rows (a slow answer is not an
outage) with the reason as a warning, rather than dropping them as upstream's
failed ``GetItems`` would.

Sonarr's ``QueueService`` answers one row per episode of a download, each with
its own id; Radarr's one row per download. A single-episode row and a movie row
keep the acquisition's id, so ``DELETE queue/{id}`` addresses the acquisition
directly; a multi-episode download's rows get stable derived ids, which
``acquisition_ids`` resolves back.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock
from time import monotonic
from typing import Protocol, cast

from starlette.requests import Request

from solarr.acquisition.service import AcquisitionService
from solarr.media import LibraryTarget
from solarr.plugins.download_clients import DownloadClientService
from solarr.plugins.indexers import IndexerService
from solarr.queue import AcquisitionRecord, AcquisitionState
from solarr.storage.projection import EPISODE, MOVIE, SERIES, native_item_key, native_target_key
from solarr_parser import Revision, parse
from solarr_plugin_api import DownloadHandle, DownloadState, DownloadStatus

from .kernel import UpstreamError
from .library import UNKNOWN_QUALITY
from .library_reads import (
    LibraryReads,
    _episodes,
    _movie,
    _series_by_id,
)
from .qualities import row as quality_row
from .qualities import surface_quality_id

__all__ = ["CompatQueue", "QueueTiming", "StatusCache", "acquisition_ids", "paged"]

# One client read may take this long; the page as a whole waits at most
# `QueueTiming.deadline` for all of them.
STATUS_TIMEOUT = 4.0
STATUS_WORKERS = 8


@dataclass(frozen=True, slots=True)
class QueueTiming:
    """How long the queue trusts and waits for client answers, in seconds.

    ``fresh_for`` is how long an answer is served without a refresh, and
    ``stale_for`` how long a stale one is still served while a background read
    refreshes it: Seerr polls every minute, so after the first page every poll
    is answered from the cache. ``deadline`` bounds the inline reads of one
    page, so the queue answers in bounded time however many downloads are live.
    """

    fresh_for: float = 30.0
    stale_for: float = 300.0
    deadline: float = 6.0


QUEUE_TIMING = QueueTiming()

_TRUE = frozenset({"true", "1"})
_FALSE = frozenset({"false", "0"})
# DownloadProtocol and QueueStatus bind by name or by number, case-insensitively.
_PROTOCOLS: Mapping[str, str] = {
    "unknown": "unknown",
    "0": "unknown",
    "usenet": "usenet",
    "1": "usenet",
    "torrent": "torrent",
    "2": "torrent",
}
_QUEUE_STATUSES: tuple[str, ...] = (
    "unknown",
    "queued",
    "paused",
    "downloading",
    "completed",
    "failed",
    "warning",
    "delay",
    "downloadClientUnavailable",
    "fallback",
)
_STATUS_NAMES: Mapping[str, str] = {
    **{name.casefold(): name for name in _QUEUE_STATUSES},
    **{str(index): name for index, name in enumerate(_QUEUE_STATUSES)},
}
# `QueueController.GetQueue`'s allowed sort keys; anything else is "timeleft".
_SORT_KEYS: Mapping[str, tuple[str, ...]] = {
    SERIES.surface: (
        "added",
        "downloadClient",
        "episode",
        "episode.airDateUtc",
        "episode.title",
        "episodes.airDateUtc",
        "episodes.title",
        "estimatedCompletionTime",
        "indexer",
        "language",
        "languages",
        "progress",
        "protocol",
        "quality",
        "series.sortTitle",
        "size",
        "status",
        "timeleft",
        "title",
    ),
    MOVIE.surface: (
        "added",
        "downloadClient",
        "estimatedCompletionTime",
        "indexer",
        "languages",
        "movies.sortTitle",
        "progress",
        "protocol",
        "quality",
        "size",
        "status",
        "timeleft",
        "title",
        "year",
    ),
}
_UNANSWERED = "download client did not answer in time"
# Derived episode-row ids occupy [2^30, 2^31): positive Int32 like upstream's
# hashed ids, and disjoint from acquisition ids below a billion.
_DERIVED_BASE = 1 << 30


class CompatQueue(LibraryReads, Protocol):
    acquisitions: AcquisitionService
    download_clients: DownloadClientService
    indexers: IndexerService


@dataclass(frozen=True, slots=True)
class _Row:
    """One queue record and the values upstream sorts it by."""

    payload: dict[str, object]
    target_id: int
    protocol: str
    status: str
    size: int
    sizeleft: int
    timeleft: int | None
    estimated: datetime | None
    added: datetime | None
    target: Mapping[str, object] | None
    episode: Mapping[str, object] | None

    @property
    def languages(self) -> list[object]:
        return cast(list[object], self.payload["languages"])


def paged(
    writes: CompatQueue, surface: str, request: Request, cache: StatusCache
) -> dict[str, object]:
    """Upstream's ``PagingResource<QueueResource>`` for this surface."""

    params = request.query_params
    try:
        page = max(1, int(params.get("page") or "1"))
        size = max(1, int(params.get("pageSize") or "10"))
    except ValueError:
        raise UpstreamError("page and pageSize must be integers") from None
    movie = surface == MOVIE.surface
    include_target = _flag(request, "includeMovie" if movie else "includeSeries")
    include_episode = False if movie else _flag(request, "includeEpisode")
    # Every Solarr acquisition has a target, so there are no unknown items to
    # add; the flag is still validated as upstream binds it.
    _flag(request, "includeUnknownMovieItems" if movie else "includeUnknownSeriesItems")
    id_field = "movieIds" if movie else "seriesIds"
    try:
        target_ids = {int(value) for value in params.getlist(id_field)}
    except ValueError:
        raise UpstreamError(f"{id_field} must be integers", property_name=id_field) from None
    protocol = params.get("protocol")
    if protocol:
        protocol = _PROTOCOLS.get(protocol.casefold())
        if protocol is None:
            raise UpstreamError("protocol is not a DownloadProtocol", property_name="protocol")
    qualities = _integers(request, "quality")
    languages = _integers(request, "languages")
    statuses: set[str] = set()
    for value in params.getlist("status"):
        name = _STATUS_NAMES.get(value.casefold())
        if name is None:
            raise UpstreamError(f"unknown queue status: {value!r}", property_name="status")
        statuses.add(name)
    sort_key, descending = _sorting(surface, request)

    rows = [
        row
        for row in _rows(writes, surface, cache, include_target, include_episode)
        if (not target_ids or row.target_id in target_ids)
        and (not protocol or row.protocol == protocol)
        and (not statuses or row.status in statuses)
        and (not qualities or _quality_id(row) in qualities)
        # `q.Languages.Any(l => languages.Contains(l.Id))`: no row states a
        # language, so a language filter matches none.
        and (not languages or any(_language_id(value) in languages for value in row.languages))
    ]
    rows = _ordered(rows, sort_key, descending)
    total = len(rows)
    records = rows[(page - 1) * size : page * size]
    if not records and page > 1:
        # Upstream's own clamp: `Math.Ceiling((decimal)(total / pageSize))`
        # divides integers first, so this is the floor.
        page = max(total // size, 1)
        records = rows[(page - 1) * size : page * size]
    return {
        "page": page,
        "pageSize": size,
        "sortKey": sort_key,
        "sortDirection": "descending" if descending else "ascending",
        "totalRecords": total,
        "records": [row.payload for row in records],
    }


def acquisition_ids(acquisitions: AcquisitionService, queue_ids: Sequence[int]) -> list[str]:
    """The acquisitions some queue ids address, each once, in first-seen order.

    A multi-episode download's derived ids resolve to its acquisition; any other
    id is the acquisition's own, as single-episode and movie rows carry it.
    """

    live = acquisitions.live()
    own = {record.id for record in live}
    derived = {
        _episode_queue_id(record.id, key): record.id
        for record in live
        if len(record.item_keys) > 1
        for key in record.item_keys
    }
    # An acquisition's own id wins: derived ids live above `_DERIVED_BASE`,
    # far past any autoincrement id, so this only settles a theoretical tie.
    return list(
        dict.fromkeys(
            str(value) if str(value) in own else derived.get(value, str(value))
            for value in queue_ids
        )
    )


def queued_target_id(writes: LibraryReads, surface: str, target: LibraryTarget) -> int | None:
    """The id of a download's target on this surface; None when its queue is not
    where the download shows."""

    projection = MOVIE if surface == MOVIE.surface else SERIES
    return writes.compat_ids.remote_id(
        projection.surface, projection.resource, native_target_key(target.owner, target.key)
    )


def _rows(
    writes: CompatQueue,
    surface: str,
    cache: StatusCache,
    include_target: bool,
    include_episode: bool,
) -> list[_Row]:
    movie = surface == MOVIE.surface
    visible: list[tuple[AcquisitionRecord, int]] = []
    for record in writes.acquisitions.live():
        if record.download_client is None or record.handle is None:
            continue
        target_id = queued_target_id(writes, surface, record.target)
        if target_id is not None:
            visible.append((record, target_id))
    observed = cache.observe(writes, [record for record, _ in visible])
    now = datetime.now(UTC)
    targets: dict[int, dict[str, object] | None] = {}
    episodes: dict[int, dict[int, dict[str, object]]] = {}
    rows: list[_Row] = []
    for record, target_id in visible:
        if target_id not in targets:
            targets[target_id] = (
                _movie(writes, target_id) if movie else _series_by_id(writes, target_id)
            )
        target = targets[target_id]
        base = _base(writes, surface, record, observed.get(record.id, _UNANSWERED), now)
        if movie:
            payload = {**base.payload, "id": int(record.id), "movieId": target_id}
            if include_target and target is not None:
                payload["movie"] = target
            rows.append(_row(base, payload, target_id, target, None))
            continue
        if target_id not in episodes:
            episodes[target_id] = {
                cast(int, row["id"]): row for row in _episodes(writes, target_id, False)
            }
        native = native_target_key(record.target.owner, record.target.key)
        episode_ids = writes.compat_ids.remote_ids(
            EPISODE.surface,
            EPISODE.resource,
            (native_item_key(native, key) for key in record.item_keys),
        )
        keys = record.item_keys or ("",)
        for key in keys:
            episode_id = episode_ids.get(native_item_key(native, key)) if key else None
            episode = None if episode_id is None else episodes[target_id].get(episode_id)
            payload = {
                **base.payload,
                "id": int(record.id) if len(keys) == 1 else _episode_queue_id(record.id, key),
                "seriesId": target_id,
                "episodeHasFile": bool(episode is not None and episode.get("hasFile")),
            }
            if episode_id is not None:
                payload["episodeId"] = episode_id
            if episode is not None:
                payload["seasonNumber"] = episode["seasonNumber"]
                if include_episode:
                    payload["episode"] = episode
            if include_target and target is not None:
                payload["series"] = target
            rows.append(_row(base, payload, target_id, target, episode))
    return rows


def _row(
    base: _Row,
    payload: dict[str, object],
    target_id: int,
    target: Mapping[str, object] | None,
    episode: Mapping[str, object] | None,
) -> _Row:
    return _Row(
        payload=payload,
        target_id=target_id,
        protocol=base.protocol,
        status=base.status,
        size=base.size,
        sizeleft=base.sizeleft,
        timeleft=base.timeleft,
        estimated=base.estimated,
        added=base.added,
        target=target,
        episode=episode,
    )


class StatusCache:
    """The client's last answer per transfer, served the way upstream serves its queue.

    Upstream answers ``GET queue`` from the tracked downloads its monitor last
    refreshed, never by asking the client inline. Here an answer younger than
    ``fresh_for`` is served as is; an older one, up to ``stale_for``, is still
    served while one background read refreshes it; only a transfer with no
    usable answer is read inline, under the page deadline. A failed read is not
    cached, so an outage surfaces on the next page that needs the transfer.
    """

    def __init__(
        self, clock: Callable[[], float] = monotonic, timing: QueueTiming = QUEUE_TIMING
    ) -> None:
        self._clock = clock
        self._timing = timing
        self._lock = Lock()
        self._answers: dict[tuple[str, str], tuple[DownloadStatus, float]] = {}
        self._refreshing: set[tuple[str, str]] = set()
        # Started by the first refresh, so a host that starts again after a
        # close gets a new one.
        self._background: ThreadPoolExecutor | None = None
        self._closed = False

    def open(self) -> None:
        """Allow background reads again, for a host that starts after a close."""

        with self._lock:
            self._closed = False

    def close(self) -> None:
        """End the background reads, waiting for one in flight."""

        with self._lock:
            self._closed = True
            background, self._background = self._background, None
        if background is not None:
            background.shutdown(cancel_futures=True)
        with self._lock:
            # A cancelled read never clears its own mark.
            self._refreshing.clear()

    def observe(
        self, writes: CompatQueue, records: Sequence[AcquisitionRecord]
    ) -> dict[str, DownloadStatus | str]:
        """Each record's client answer, or why there is none, within one deadline."""

        now = self._clock()
        served: dict[str, DownloadStatus | str] = {}
        missing: list[AcquisitionRecord] = []
        stale: list[AcquisitionRecord] = []
        with self._lock:
            wanted = {_transfer(record) for record in records}
            # Settled or removed transfers are forgotten with the page that
            # no longer lists them.
            for key in self._answers.keys() - wanted:
                del self._answers[key]
            for record in records:
                key = _transfer(record)
                cached = self._answers.get(key)
                age = None if cached is None else now - cached[1]
                if cached is None or age is None or age >= self._timing.stale_for:
                    missing.append(record)
                    continue
                served[record.id] = cached[0]
                if (
                    age >= self._timing.fresh_for
                    and key not in self._refreshing
                    and not self._closed
                ):
                    self._refreshing.add(key)
                    stale.append(record)
            if stale:
                if self._background is None:
                    self._background = ThreadPoolExecutor(
                        max_workers=STATUS_WORKERS,
                        thread_name_prefix="solarr-compat-queue-refresh",
                    )
                for record in stale:
                    self._background.submit(self._refresh, writes, record)
        served.update(self._read_now(writes, missing))
        return served

    def _refresh(self, writes: CompatQueue, record: AcquisitionRecord) -> None:
        key = _transfer(record)
        try:
            answer = _read(writes, record)
            with self._lock:
                if isinstance(answer, DownloadStatus):
                    self._answers[key] = (answer, self._clock())
                else:
                    self._answers.pop(key, None)
        finally:
            with self._lock:
                self._refreshing.discard(key)

    def _read_now(
        self, writes: CompatQueue, records: Sequence[AcquisitionRecord]
    ) -> dict[str, DownloadStatus | str]:
        if not records:
            return {}
        executor = ThreadPoolExecutor(
            max_workers=min(STATUS_WORKERS, len(records)),
            thread_name_prefix="solarr-compat-queue",
        )
        try:
            futures: dict[str, tuple[AcquisitionRecord, Future[DownloadStatus | str]]] = {
                record.id: (record, executor.submit(_read, writes, record)) for record in records
            }
            wait([future for _, future in futures.values()], timeout=self._timing.deadline)
            answers: dict[str, DownloadStatus | str] = {}
            observed = self._clock()
            with self._lock:
                for key, (record, future) in futures.items():
                    answer = future.result() if future.done() else _UNANSWERED
                    answers[key] = answer
                    if isinstance(answer, DownloadStatus):
                        self._answers[_transfer(record)] = (answer, observed)
            return answers
        finally:
            # A read still running past the deadline finishes on its own (the
            # boundary bounds it); nothing waits for it.
            executor.shutdown(wait=False, cancel_futures=True)


def _transfer(record: AcquisitionRecord) -> tuple[str, str]:
    return (record.download_client or "", record.handle or "")


def _read(writes: CompatQueue, record: AcquisitionRecord) -> DownloadStatus | str:
    try:
        return writes.download_clients.download_status_with_timeout(
            cast(str, record.download_client),
            DownloadHandle(cast(str, record.handle)),
            timeout=STATUS_TIMEOUT,
        )
    except TimeoutError:
        return _UNANSWERED
    except Exception as error:  # noqa: BLE001 -- one client never fails the queue
        return str(error) or type(error).__name__


def _base(
    writes: CompatQueue,
    surface: str,
    record: AcquisitionRecord,
    observed: DownloadStatus | str,
    now: datetime,
) -> _Row:
    """The fields every row of one download shares."""

    release = record.release
    telemetry = observed.telemetry if isinstance(observed, DownloadStatus) else None
    status, state, tracked, messages, error = _states(observed)
    blocked = state == "importPending" and bool(record.import_failures)
    size = (
        telemetry.total_bytes
        if telemetry is not None and telemetry.total_bytes is not None
        else (0 if release is None or release.size is None else release.size)
    )
    sizeleft = _size_left(observed, size)
    timeleft = None
    if isinstance(observed, DownloadStatus):
        if observed.state is DownloadState.COMPLETED:
            timeleft = 0
        elif telemetry is not None and telemetry.eta_seconds is not None:
            timeleft = max(0, telemetry.eta_seconds)
    title = (
        telemetry.name
        if telemetry is not None and telemetry.name
        else (record.query if release is None else release.title)
    )
    added = _grabbed_at(writes, record.id)
    protocol = _protocol(None if release is None else release.protocol)
    payload: dict[str, object] = {
        "languages": [],
        "quality": _quality(writes, surface, record),
        "customFormats": list(record.matched_formats),
        "customFormatScore": record.format_score,
        "size": size,
        "title": title,
        "status": status,
        "trackedDownloadStatus": "warning" if blocked else tracked,
        "trackedDownloadState": "importBlocked" if blocked else state,
        "statusMessages": (
            _import_blocked_messages(surface, record)
            if blocked
            else [{"title": title, "messages": [message]} for message in messages]
        ),
        "downloadId": record.handle or "",
        "protocol": protocol,
        "downloadClient": writes.download_clients.display_name(record.download_client or ""),
        "downloadClientHasPostImportCategory": False,
        "indexer": "" if record.indexer is None else writes.indexers.display_name(record.indexer),
        "sizeleft": sizeleft,
    }
    estimated = None
    if timeleft is not None:
        estimated = now + timedelta(seconds=timeleft)
        payload["timeleft"] = _timespan(timeleft)
        payload["estimatedCompletionTime"] = _time(estimated)
    if added is not None:
        payload["added"] = _time(added)
    if error:
        payload["errorMessage"] = error
    return _Row(
        payload=payload,
        target_id=0,
        protocol=protocol,
        status=status,
        size=size,
        sizeleft=sizeleft,
        timeleft=timeleft,
        estimated=estimated,
        added=added,
        target=None,
        episode=None,
    )


def _import_blocked_messages(surface: str, record: AcquisitionRecord) -> list[dict[str, object]]:
    """Upstream's warning for an import that placed only some files.

    ``CompletedDownloadService.Import``: a fixed first message, then each file
    not imported by name with its errors, ordered by path, and the state
    ``importBlocked``. Only files that failed to be placed are named: the
    others are this host's notes in the entry's message.
    """

    expected = (
        "One or more movies expected in this release were not imported or missing"
        if surface == MOVIE.surface
        else "One or more episodes expected in this release were not imported or missing "
        "from the release"
    )
    messages: list[dict[str, object]] = [{"title": expected, "messages": []}]
    messages.extend(
        {"title": failure.file, "messages": [failure.reason]}
        for failure in sorted(record.import_failures, key=lambda failure: failure.file)
    )
    return messages


def _states(observed: DownloadStatus | str) -> tuple[str, str, str, tuple[str, ...], str]:
    """``status``, ``trackedDownloadState``, ``trackedDownloadStatus``, messages, error.

    ``status`` is the client item's own (``DownloadItemStatus`` names);
    the tracked state is upstream's monitor: still transferring is
    ``downloading``, finished and waiting for the import that the next monitor
    pass runs is ``importPending``, and a client-reported failure is
    ``failedPending`` with ``error`` (``TrackedDownload.Fail``) until the
    monitor settles it and it leaves the queue. A stalled downloading transfer
    is the client item's ``warning`` with its message as ``error``, while the
    tracked download stays ``ok``: upstream warns the tracked download only
    for import problems. A stalled queued one (unresolved magnet metadata)
    stays ``queued`` and carries its message too, as upstream's queue copies
    every item's message (ADR-0064).
    """

    if isinstance(observed, str):
        return "downloadClientUnavailable", "downloading", "warning", (observed,), observed
    match observed.state:
        case DownloadState.QUEUED:
            return "queued", "downloading", "ok", (), observed.message if observed.stalled else ""
        case DownloadState.DOWNLOADING if observed.stalled:
            return "warning", "downloading", "ok", (), observed.message
        case DownloadState.DOWNLOADING:
            return "downloading", "downloading", "ok", (), ""
        case DownloadState.COMPLETED:
            return "completed", "importPending", "ok", (), ""
        case DownloadState.FAILED:
            message = observed.message or "download failed"
            return "failed", "failedPending", "error", (message,), message


def _size_left(observed: DownloadStatus | str, size: int) -> int:
    if not isinstance(observed, DownloadStatus):
        return size
    if observed.state is DownloadState.COMPLETED:
        return 0
    telemetry = observed.telemetry
    if telemetry is not None and telemetry.remaining_bytes is not None:
        return max(0, telemetry.remaining_bytes)
    if telemetry is not None and telemetry.progress is not None:
        return max(0, round(size * (1 - min(1.0, telemetry.progress))))
    return size


def _grabbed_at(writes: CompatQueue, acquisition_id: str) -> datetime | None:
    """When the download was grabbed — upstream's ``TrackedDownload.Added``."""

    return next(
        (
            transition.recorded
            for transition in writes.acquisitions.history(acquisition_id)
            if transition.state is AcquisitionState.GRABBED
        ),
        None,
    )


def _quality(writes: CompatQueue, surface: str, record: AcquisitionRecord) -> dict[str, object]:
    interpretation = None if record.release is None else parse(record.release.title)
    revision = interpretation.quality.revision if interpretation is not None else Revision()
    quality_id = (
        None
        if record.quality is None
        else surface_quality_id(writes.profiles.registry, surface, record.quality)
    )
    entry = None if quality_id is None else quality_row(surface, quality_id)
    return {
        "quality": dict(UNKNOWN_QUALITY if entry is None else entry.quality),
        "revision": {
            "version": revision.version,
            "real": revision.real,
            "isRepack": revision.is_repack,
        },
    }


def _protocol(value: str | None) -> str:
    folded = (value or "").casefold()
    return folded if folded in {"usenet", "torrent"} else "unknown"


def _episode_queue_id(acquisition_id: str, item_key: str) -> int:
    """A stable positive 31-bit id for one episode row of a multi-episode download."""

    digest = hashlib.sha1(f"solarr-queue-{acquisition_id}-{item_key}".encode()).digest()
    return _DERIVED_BASE + int.from_bytes(digest[:4], "big") % _DERIVED_BASE


def _integers(request: Request, name: str) -> set[int]:
    try:
        return {int(value) for value in request.query_params.getlist(name)}
    except ValueError:
        raise UpstreamError(f"{name} must be integers", property_name=name) from None


def _quality_id(row: _Row) -> int:
    quality = cast(Mapping[str, object], row.payload["quality"])
    return cast(int, cast(Mapping[str, object], quality["quality"])["id"])


def _language_id(value: object) -> int:
    return cast(int, cast(Mapping[str, object], value).get("id", -1))


def _flag(request: Request, name: str) -> bool:
    raw = request.query_params.get(name)
    if raw is None or raw == "":
        return False
    value = raw.casefold()
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise UpstreamError(f"{name} must be a boolean", property_name=name)


def _sorting(surface: str, request: Request) -> tuple[str, bool]:
    """The resolved sort key and whether it is descending.

    ``PagingResource`` defaults a missing direction to descending; an explicit
    ``default`` becomes the controller's ascending.
    """

    requested = (request.query_params.get("sortKey") or "").casefold()
    sort_key = next((key for key in _SORT_KEYS[surface] if key.casefold() == requested), "timeleft")
    raw = (request.query_params.get("sortDirection") or "").casefold()
    if raw in {"", "descending", "2"}:
        return sort_key, True
    if raw in {"ascending", "default", "0", "1"}:
        return sort_key, False
    raise UpstreamError("sortDirection is not a SortDirection", property_name="sortDirection")


def _ordered(rows: list[_Row], sort_key: str, descending: bool) -> list[_Row]:
    """Upstream's ordering, then its tiebreak: most progress first."""

    def progress(row: _Row) -> float:
        return 0.0 if row.size == 0 else 100 - (row.sizeleft / row.size * 100)

    rows = sorted(rows, key=progress, reverse=True)
    key = _SORTERS.get(sort_key, _SORTERS["timeleft"])
    present = [row for row in rows if key(row) is not None]
    missing = [row for row in rows if key(row) is None]
    present.sort(key=lambda row: cast(_Comparable, key(row)), reverse=descending)
    # Upstream's null-tolerant comparers order an unknown time as the largest.
    return [*present, *missing] if not descending else [*missing, *present]


type _Comparable = int | float | str | tuple[int, ...]


def _target_value(row: _Row, name: str) -> object:
    return (row.target or {}).get(name)


def _episode_value(name: str) -> Callable[[_Row], _Comparable]:
    return lambda row: str((row.episode or {}).get(name) or "")


_SORTERS: Mapping[str, Callable[[_Row], _Comparable | None]] = {
    "timeleft": lambda row: row.timeleft,
    "estimatedCompletionTime": lambda row: (
        None if row.estimated is None else row.estimated.timestamp()
    ),
    "added": lambda row: None if row.added is None else row.added.timestamp(),
    "protocol": lambda row: ("unknown", "usenet", "torrent").index(row.protocol),
    "indexer": lambda row: str(row.payload.get("indexer") or "").casefold(),
    "downloadClient": lambda row: str(row.payload.get("downloadClient") or "").casefold(),
    # `QueueStatus.ToString()`: the enum's PascalCase name.
    "status": lambda row: row.status[:1].upper() + row.status[1:],
    "title": lambda row: str(row.payload.get("title") or ""),
    "size": lambda row: row.size,
    # Upstream's literal `100 - (SizeLeft / Math.Max(Size * 100, 1))`, quirk
    # included: it is not the tiebreak's percentage, and a sort must match.
    "progress": lambda row: 100 - (row.sizeleft / max(row.size * 100, 1)),
    # Upstream falls back to the download's title for an unknown series.
    "series.sortTitle": lambda row: str(_target_value(row, "sortTitle") or row.payload["title"]),
    "movies.sortTitle": lambda row: str(_target_value(row, "sortTitle") or row.payload["title"]),
    "episode": lambda row: cast(int, (row.episode or {}).get("id") or 0),
    "episode.airDateUtc": _episode_value("airDateUtc"),
    "episodes.airDateUtc": _episode_value("airDateUtc"),
    "episode.title": _episode_value("title"),
    "episodes.title": _episode_value("title"),
    "quality": _quality_id,
    "language": lambda _row: 0,
    "languages": lambda _row: 0,
    "year": lambda row: cast(int, _target_value(row, "year") or 0),
}


def _timespan(seconds: int) -> str:
    """A .NET ``TimeSpan`` as System.Text.Json writes it: ``[d.]hh:mm:ss``."""

    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    clock = f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{days}.{clock}" if days else clock


def _time(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
