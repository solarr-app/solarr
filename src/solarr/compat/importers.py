"""Sonarr and Radarr database importers (ADR-0022 Decision 6).

The source file is opened read-only and never migrated or written to: a user's
live Sonarr has to survive being imported from. Solarr's own writes happen
afterwards, through the ordinary services and the write coordinator, so an
import is not a privileged path into the database.

Idempotence is by explicit mapping — ``(source, kind, source id) -> native
key`` — so a second run reconciles instead of duplicating. Reconciling updates
what upstream changed and *reports* what it would have had to destroy: an
episode that has disappeared upstream is kept and noted, never deleted. A
title this host already manages natively is found by its external id and
linked, not imported a second time.

Every translation that fails becomes a note in the report. An importer that
quietly dropped what it could not express would be worse than one that refused
outright, because the user would find out from the wrong grab months later.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from solarr.acquisition.upgrades import ItemFileService
from solarr.library.naming import NamingService
from solarr.library.service import LibraryDetailService, RootFolderService
from solarr.policy.profiles import CustomFormatService, QualityProfileService
from solarr.storage.database import LibraryStore
from solarr.storage.folders import RootFolder, normalize_root_path
from solarr.storage.imports import ImportMappingStore

from ._import_library import LibraryImportServices, import_movies, import_series
from ._import_quality import import_formats, import_profiles
from ._import_source import as_integer, as_text, has_table, read
from .naming_config import adopt as adopt_naming

__all__ = ["RADARR", "SONARR", "ImportNote", "ImportReport", "UpstreamImporter", "report_payload"]

SONARR = "sonarr"
RADARR = "radarr"


@dataclass(frozen=True, slots=True)
class ImportNote:
    """One thing the import could not translate, or refused to destroy."""

    kind: str
    detail: str
    source_id: int | None = None


@dataclass(slots=True)
class ImportReport:
    """What one import did, and what it declined to do."""

    source: str
    created: dict[str, int] = field(default_factory=dict[str, int])
    updated: dict[str, int] = field(default_factory=dict[str, int])
    notes: list[ImportNote] = field(default_factory=list[ImportNote])

    def count(self, kind: str, *, existed: bool) -> None:
        counts = self.updated if existed else self.created
        counts[kind] = counts.get(kind, 0) + 1

    def note(self, kind: str, detail: str, source_id: int | None = None) -> None:
        self.notes.append(ImportNote(kind, detail, source_id))


def report_payload(report: ImportReport) -> dict[str, object]:
    """The report as plain data, for the CLI and any surface that grows one."""

    return {
        "source": report.source,
        "created": dict(sorted(report.created.items())),
        "updated": dict(sorted(report.updated.items())),
        "notes": [
            {"kind": note.kind, "detail": note.detail, "source_id": note.source_id}
            for note in report.notes
        ],
    }


class UpstreamImporter:
    """Translates one upstream application database into Solarr's own state."""

    def __init__(
        self,
        library: LibraryStore,
        profiles: QualityProfileService,
        formats: CustomFormatService,
        files: ItemFileService,
        mappings: ImportMappingStore,
        folders: RootFolderService,
        details: LibraryDetailService,
        naming: NamingService,
        *,
        recover_unmapped: bool = False,
    ) -> None:
        self._library = library
        self._naming = naming
        self._recover_unmapped = recover_unmapped
        self._profiles = profiles
        self._formats = formats
        self._files = files
        self._mappings = mappings
        self._folders = folders
        self._details = details

    def run(self, source: str, database: Path) -> ImportReport:
        """Import formats, then profiles, root folders and naming, then the library.

        The order is a dependency: a profile scores formats by key, an item
        file names a quality its profile has to rank, and a target names the
        root folder it sits under, so nothing here can be translated before the
        thing it refers to exists.
        """

        if source not in (SONARR, RADARR):
            raise ValueError(f"unknown upstream application: {source!r}")
        report = ImportReport(source)
        import_formats(
            self._formats,
            self._mappings,
            recover_unmapped=self._recover_unmapped,
            source=source,
            database=database,
            report=report,
        )
        import_profiles(
            self._profiles,
            self._formats,
            self._mappings,
            recover_unmapped=self._recover_unmapped,
            source=source,
            database=database,
            report=report,
        )
        self._import_root_folders(source, database, report)
        self._import_naming(source, database, report)
        services = LibraryImportServices(
            library=self._library,
            profiles=self._profiles,
            files=self._files,
            mappings=self._mappings,
            folders=self._folders,
            details=self._details,
        )
        if source == SONARR:
            import_series(services, source, database, report)
        else:
            import_movies(services, source, database, report)
        return report

    def _import_root_folders(self, source: str, database: Path, report: ImportReport) -> None:
        """Upstream's root folders, one native record each (ADR-0026 Decision 1).

        Both applications can hold the same directory, so a folder already
        imported from the other one is reconciled onto its existing record
        rather than added a second time. The path is the folder's key and
        upstream has no label for it, so an imported folder is unnamed.
        """

        if not has_table(database, "RootFolders"):
            report.note("root-folder", "the source declares no root folders")
            return
        for row in read(database, "SELECT Id, Path FROM RootFolders ORDER BY Id"):
            source_id = as_integer(row.get("Id"))
            path = normalize_root_path(as_text(row.get("Path")))
            if source_id is None or not path:
                report.note("root-folder", "row has no id or path", source_id)
                continue
            existing = self._mappings.resolve(source, "root-folder", source_id)
            if existing is None and path in {folder.path for folder in self._folders.list()}:
                existing = path
            key = (
                existing
                if existing is not None
                else self._folders.adopt(RootFolder(None, path)).key
            )
            self._mappings.remember(source, "root-folder", source_id, key)
            report.count("root-folder", existed=existing is not None)

    def _import_naming(self, source: str, database: Path, report: ImportReport) -> None:
        """Upstream's naming config, so the next import names files as upstream did.

        The table's columns are the API resource's properties in PascalCase;
        Radarr's rename switch may carry Sonarr's column name,
        ``RenameEpisodes``, so either is read. What Solarr cannot render or
        honour is noted, never a reason to fail the import (ADR-0050
        Decision 8). A source with no stored config leaves Solarr's naming as
        it is.
        """

        if not has_table(database, "NamingConfig"):
            return
        rows = read(database, "SELECT * FROM NamingConfig ORDER BY Id LIMIT 1")
        if not rows:
            return
        settings = {column[:1].lower() + column[1:]: value for column, value in rows[0].items()}
        if source == RADARR and "renameMovies" not in settings:
            settings["renameMovies"] = settings.get("renameEpisodes")
        for detail in adopt_naming(self._naming, source, settings):
            report.note("naming", detail)
