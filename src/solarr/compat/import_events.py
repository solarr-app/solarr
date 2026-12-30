"""Project committed imports onto compatibility and notifier transports."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import suppress
from datetime import UTC, datetime
from typing import Protocol, cast

from solarr.events import EventBus, ImportCompleted
from solarr.plugins.download_clients import DownloadClientService
from solarr.plugins.indexers import IndexerService
from solarr.policy.profiles import CustomFormatService
from solarr.storage.projection import EPISODE, MOVIE, SERIES, native_item_key, native_target_key
from solarr_plugin_api import (
    ImportNotificationPayload,
    NotificationCustomFormat,
    NotificationDownload,
    NotificationEvent,
    NotificationFile,
    NotificationItem,
    NotificationLanguage,
    NotificationRelease,
    NotificationSubject,
    NotificationSubjectKind,
)

from . import library_reads
from .custom_formats import upstream_expressible
from .library_reads import LibraryReads
from .signalr import EventListener, Unsubscribe

__all__ = ["CompatImportEvents", "import_notification"]


class ProvenanceReads(Protocol):
    download_clients: DownloadClientService
    indexers: IndexerService


class ImportReads(LibraryReads, ProvenanceReads, Protocol):
    formats: CustomFormatService


class Resolve(Protocol):
    def __call__(self) -> ImportReads: ...


def import_notification(
    reads: ProvenanceReads,
    event: ImportCompleted,
    subject: NotificationSubject,
    items: tuple[NotificationItem, ...],
    file: NotificationFile,
    custom_formats: tuple[NotificationCustomFormat, ...] = (),
) -> NotificationEvent | None:
    """What an import says about ``subject``; None without the record of its grab."""

    record = event.record
    release = record.release
    if (
        release is None
        or record.indexer is None
        or record.download_client is None
        or record.handle is None
    ):
        return None
    client = reads.download_clients.get(record.download_client).instance
    payload = ImportNotificationPayload(
        "Solarr",
        "",
        subject,
        items,
        file,
        NotificationRelease(
            release.title,
            reads.indexers.display_name(record.indexer),
            release.size or file.size,
        ),
        NotificationDownload(client.name, release.protocol.capitalize(), record.handle),
        event.is_upgrade,
        custom_formats,
        custom_format_score=record.format_score,
    )
    return NotificationEvent("download.imported", datetime.now(UTC), payload)


def _named_formats(
    reads: ImportReads, surface: str, keys: Sequence[str]
) -> tuple[NotificationCustomFormat, ...]:
    """The matched formats as the compat collection answers them.

    A format deleted since the grab has no id any more and is skipped before
    it is read, so one dropped format never costs the whole notification. A
    format upstream cannot state is not in the collection, so its id would
    resolve to nothing (ADR-0074). The score stays the decision's own.
    """

    named: list[NotificationCustomFormat] = []
    for key in keys:
        remote_id = reads.compat_ids.remote_id(surface, "customformat", key)
        if remote_id is None:
            continue
        with suppress(LookupError):
            item = reads.formats.get(key)
            if upstream_expressible(item):
                named.append(NotificationCustomFormat(remote_id, item.name))
    return tuple(named)


class CompatImportEvents:
    """Adapt host import events using the committed compatibility projection."""

    def __init__(self, events: EventBus, resolve: Resolve) -> None:
        self._events = events
        self._resolve = resolve
        #: The kinds a compatibility surface has a shape for.
        self._parts = {
            "movie": self._movie_notification_parts,
            "tv": self._series_notification_parts,
        }

    def handles(self, owner: str) -> bool:
        return owner in self._parts

    def subscribe(self, surface: str, listener: EventListener) -> Unsubscribe:
        def imported(event: ImportCompleted) -> None:
            reads = self._resolve()
            project = {
                (MOVIE.surface, "movie"): self._broadcast_movie,
                (EPISODE.surface, "tv"): self._broadcast_episodes,
            }.get((surface, event.record.target.owner))
            if project is not None:
                project(reads, event, listener)

        subscription = self._events.subscribe(ImportCompleted, imported)
        return lambda: self._events.unsubscribe(subscription)

    def notification(self, event: ImportCompleted) -> NotificationEvent | None:
        """Build a provider-neutral notification from state committed by the import."""

        reads = self._resolve()
        project = self._parts.get(event.record.target.owner)
        if project is None:
            return None
        subject, items, file = project(reads, event)
        if subject is None or file is None:
            return None
        surface = {
            NotificationSubjectKind.MOVIE: MOVIE.surface,
            NotificationSubjectKind.SERIES: SERIES.surface,
        }[subject.kind]
        custom_formats = _named_formats(reads, surface, event.record.matched_formats)
        return import_notification(reads, event, subject, items, file, custom_formats)

    def _broadcast_movie(
        self, reads: LibraryReads, event: ImportCompleted, listener: EventListener
    ) -> None:
        resource = self._movie(reads, event)
        if resource is not None:
            listener({"body": {"action": "updated", "resource": resource}, "name": "movie"})

    def _broadcast_episodes(
        self, reads: LibraryReads, event: ImportCompleted, listener: EventListener
    ) -> None:
        for resource in self._episode_resources(reads, event):
            listener({"body": {"action": "updated", "resource": resource}, "name": "episode"})

    def _movie_notification_parts(
        self, reads: LibraryReads, event: ImportCompleted
    ) -> tuple[NotificationSubject | None, tuple[NotificationItem, ...], NotificationFile | None]:
        resource = self._movie(reads, event)
        if resource is None:
            return None, (), None
        return (
            _subject(resource, NotificationSubjectKind.MOVIE),
            (),
            _file(_mapping(resource.get("movieFile")), event.source_path),
        )

    def _series_notification_parts(
        self, reads: LibraryReads, event: ImportCompleted
    ) -> tuple[NotificationSubject | None, tuple[NotificationItem, ...], NotificationFile | None]:
        resource = self._series(reads, event)
        if resource is None:
            return None, (), None
        subject = _subject(resource, NotificationSubjectKind.SERIES)
        episode_rows = self._episode_resources(reads, event)
        items = tuple(_item(row, subject.id) for row in episode_rows) if subject else ()
        file = (
            _file(_mapping(episode_rows[0].get("episodeFile")), event.source_path)
            if episode_rows
            else None
        )
        return subject, items, file

    @staticmethod
    def _movie(reads: LibraryReads, event: ImportCompleted) -> dict[str, object] | None:
        native = native_target_key(event.record.target.owner, event.record.target.key)
        remote_id = reads.compat_ids.remote_id(MOVIE.surface, MOVIE.resource, native)
        if remote_id is None:
            return None
        # That movie alone: the whole list cost every import time in step with
        # the library's size.
        return library_reads._movie(reads, remote_id)

    @staticmethod
    def _series(reads: LibraryReads, event: ImportCompleted) -> dict[str, object] | None:
        native = native_target_key(event.record.target.owner, event.record.target.key)
        remote_id = reads.compat_ids.remote_id(SERIES.surface, SERIES.resource, native)
        if remote_id is None:
            return None
        return library_reads._series_by_id(reads, remote_id)

    @staticmethod
    def _episode_resources(
        reads: LibraryReads, event: ImportCompleted
    ) -> tuple[dict[str, object], ...]:
        native = native_target_key(event.record.target.owner, event.record.target.key)
        series_id = reads.compat_ids.remote_id(SERIES.surface, SERIES.resource, native)
        if series_id is None:
            return ()
        wanted = {
            remote_id
            for item_key in event.record.item_keys
            if (
                remote_id := reads.compat_ids.remote_id(
                    EPISODE.surface,
                    EPISODE.resource,
                    native_item_key(native, item_key),
                )
            )
            is not None
        }
        return tuple(
            row
            for row in library_reads._episodes(reads, series_id, True)
            if row.get("id") in wanted
        )


def _mapping(value: object) -> Mapping[str, object] | None:
    return cast("Mapping[str, object]", value) if isinstance(value, dict) else None


def _integer(row: Mapping[str, object], key: str) -> int:
    value = row.get(key)
    return value if isinstance(value, int) else 0


def _string(row: Mapping[str, object], key: str) -> str:
    value = row.get(key)
    return value if isinstance(value, str) else ""


def _identifiers(row: Mapping[str, object]) -> dict[str, str]:
    return {
        key.removesuffix("Id").lower(): str(value)
        for key in ("tvdbId", "tvMazeId", "tmdbId", "imdbId")
        if (value := row.get(key)) not in (None, "", 0)
    }


def _subject(
    row: Mapping[str, object], kind: NotificationSubjectKind
) -> NotificationSubject | None:
    remote_id = _integer(row, "id")
    year = _integer(row, "year")
    title = _string(row, "title")
    path = _string(row, "path")
    if remote_id < 1 or year < 1 or not title or not path:
        return None
    genres = cast("list[object] | None", row.get("genres"))
    language = _mapping(row.get("originalLanguage")) or {}
    language_name = _string(language, "name")
    return NotificationSubject(
        kind,
        remote_id,
        title,
        year,
        path,
        _identifiers(row),
        title_slug=_string(row, "titleSlug"),
        overview=_string(row, "overview"),
        release_date=_string(row, "releaseDate"),
        genres=tuple(value for value in genres if isinstance(value, str))
        if isinstance(genres, list)
        else (),
        series_type=_string(row, "seriesType") or "standard",
        original_language=NotificationLanguage(_integer(language, "id"), language_name)
        if language_name
        else None,
    )


def _item(row: Mapping[str, object], subject_id: int) -> NotificationItem:
    air_date_utc = _string(row, "airDateUtc")
    return NotificationItem(
        _integer(row, "id"),
        _string(row, "title") or f"Episode {_integer(row, 'episodeNumber')}",
        subject_id,
        _integer(row, "seasonNumber"),
        _integer(row, "episodeNumber"),
        _identifiers(row),
        overview=_string(row, "overview"),
        air_date=_string(row, "airDate"),
        air_date_utc=datetime.fromisoformat(air_date_utc) if air_date_utc else None,
        finale_type=_string(row, "finaleType") or None,
    )


def _file(row: Mapping[str, object] | None, source_path: str) -> NotificationFile | None:
    if row is None:
        return None
    quality_wrapper = _mapping(row.get("quality")) or {}
    quality = _mapping(quality_wrapper.get("quality")) or {}
    revision = _mapping(quality_wrapper.get("revision")) or {}
    path = _string(row, "path")
    relative_path = _string(row, "relativePath")
    remote_id = _integer(row, "id")
    if remote_id < 1 or not path or not relative_path:
        return None
    return NotificationFile(
        remote_id,
        relative_path,
        path,
        source_path or path,
        _string(quality, "name") or "Unknown",
        max(_integer(revision, "version"), 1),
        _string(row, "releaseGroup"),
        _string(row, "sceneName") or relative_path,
        max(_integer(row, "size"), 0),
        datetime.now(UTC),
        files=(path,),
    )
