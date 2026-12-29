"""What a committed import says to notifiers.

The compatibility projection speaks for the kinds its surfaces know. Any other
kind is described from what its module presents, the stored metadata and the
item file, so core never asks which kind it is.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from solarr.compat.import_events import CompatImportEvents
from solarr.download_clients import DownloadClientService
from solarr.events import ImportCompleted
from solarr.files import ItemFile
from solarr.indexers import IndexerService
from solarr.library import LibraryDetailService, RootFolderService
from solarr.media.presentation import PresentableModule
from solarr.media_types import MediaTypeRegistry
from solarr.profiles import QualityProfileService
from solarr.storage import TargetMetadataStore
from solarr.upgrades import ItemFileService
from solarr_plugin_api import (
    ImportNotificationPayload,
    MetadataResult,
    NotificationDownload,
    NotificationEvent,
    NotificationFile,
    NotificationRelease,
    NotificationSubject,
    NotificationSubjectKind,
)

__all__ = ["ImportNotifications"]


class ImportReads(Protocol):
    details: LibraryDetailService
    target_metadata: TargetMetadataStore
    item_files: ItemFileService
    root_folders: RootFolderService
    profiles: QualityProfileService
    indexers: IndexerService
    download_clients: DownloadClientService


class ImportNotifications:
    def __init__(
        self,
        compat: CompatImportEvents,
        resolve: Callable[[], ImportReads],
        media_types: MediaTypeRegistry,
    ) -> None:
        self._compat = compat
        self._resolve = resolve
        self._media_types = media_types

    def notification(self, event: ImportCompleted) -> NotificationEvent | None:
        """The notification for this import; None when there is nothing to say."""

        # A kind the compatibility surfaces know is theirs alone to describe,
        # so what they cannot project is not sent in another shape.
        if self._compat.handles(event.record.target.owner):
            return self._compat.notification(event)
        return self._native(event)

    def _native(self, event: ImportCompleted) -> NotificationEvent | None:
        record = event.record
        release = record.release
        if (
            release is None
            or record.indexer is None
            or record.download_client is None
            or record.handle is None
        ):
            return None
        reads = self._resolve()
        target = record.target
        module = self._media_types.module_for(target.owner, target.key)
        details = reads.details.get(target)
        item_file = next(
            (
                found
                for key in record.item_keys
                if (found := reads.item_files.get(target, key)) is not None
            ),
            None,
        )
        if (
            not isinstance(module, PresentableModule)
            or details is None
            or details.path is None
            or details.root_folder is None
            or item_file is None
            or item_file.id is None
        ):
            return None
        presented = module.presentation(target)
        if presented.kind not in NotificationSubjectKind:
            return None
        stored = reads.target_metadata.get(target)
        subject = _subject(
            NotificationSubjectKind(presented.kind),
            target.key,
            presented.title,
            presented.year or 0,
            details.path,
            None if stored is None else stored.result,
        )
        file = self._file(
            reads,
            item_file,
            details.path,
            reads.root_folders.get(details.root_folder).path,
            event.source_path,
        )
        client = reads.download_clients.get(record.download_client).instance
        payload = ImportNotificationPayload(
            "Solarr",
            "",
            subject,
            (),
            file,
            NotificationRelease(
                release.title,
                reads.indexers.display_name(record.indexer),
                release.size or file.size,
            ),
            NotificationDownload(client.name, release.protocol.capitalize(), record.handle),
            event.is_upgrade,
            custom_format_score=record.format_score,
        )
        return NotificationEvent("download.imported", datetime.now(UTC), payload)

    def _file(
        self,
        reads: ImportReads,
        item_file: ItemFile,
        folder: str,
        root: str,
        source_path: str,
    ) -> NotificationFile:
        assert item_file.id is not None
        # An item of several files is named by the folder that holds them.
        path = item_file.path if len(item_file.all_parts) == 1 else folder
        relative = os.path.relpath(path, root)
        registry = reads.profiles.registry_for(self._media_types.domain_for(item_file.target.owner))
        return NotificationFile(
            item_file.id,
            relative,
            path,
            source_path or path,
            registry.get(item_file.quality).name,
            item_file.revision.version,
            "",
            item_file.release_title or relative,
            item_file.size or 0,
            datetime.now(UTC),
            files=item_file.all_paths,
        )


def _subject(
    kind: NotificationSubjectKind,
    key: str,
    title: str,
    year: int,
    path: str,
    metadata: MetadataResult | None,
) -> NotificationSubject:
    def credited(role: str) -> tuple[str, ...]:
        credits = () if metadata is None else metadata.credits
        names = (credit.name.strip() for credit in credits if credit.role.casefold() == role)
        return tuple(dict.fromkeys(name for name in names if name))

    released = None if metadata is None else metadata.release_date
    return NotificationSubject(
        kind,
        0,
        title,
        year,
        path,
        {}
        if metadata is None
        else {found.namespace: found.value for found in metadata.identifiers},
        overview="" if metadata is None else metadata.overview,
        release_date="" if released is None else released.isoformat(),
        genres=() if metadata is None else metadata.genres,
        key=key,
        authors=credited("author"),
        narrators=credited("narrator"),
    )
