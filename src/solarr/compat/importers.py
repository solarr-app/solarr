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

import json
import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path, PurePosixPath
from typing import cast

from solarr.acquisition.upgrades import ItemFileService
from solarr.files.records import ItemFile
from solarr.library.naming import NamingService
from solarr.library.scene_numbering import merge_scene_numbers, select_differing_scene_numbers
from solarr.library.service import LibraryDetailService, RootFolderService
from solarr.media import (
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieRecord,
    SceneNumber,
    TitleAlias,
    TvRecord,
    alias_key,
    distinct_aliases,
)
from solarr.policy.formats import CustomFormat, Specification
from solarr.policy.profiles import CustomFormatService, QualityProfileService
from solarr.quality.definitions import VIDEO_DOMAIN, QualityGroup, QualityProfile
from solarr.storage.database import LibraryStore
from solarr.storage.details import TargetDetails
from solarr.storage.folders import RootFolder, normalize_root_path
from solarr.storage.imports import ImportMappingStore
from solarr_parser import InterpretationShape, Revision, normalize_title

from .library import parse_radarr_minimum_availability
from .naming_config import adopt as adopt_naming
from .qualities import native_definition
from .qualities import row as quality_row
from .specifications import read_specification
from .vocabulary import SURFACE_KINDS

__all__ = ["RADARR", "SONARR", "ImportNote", "ImportReport", "UpstreamImporter", "report_payload"]

SONARR = "sonarr"
RADARR = "radarr"

_SLUG = re.compile(r"[^a-z0-9]+")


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


def _slug(value: str, fallback: str) -> str:
    slug = _SLUG.sub("-", value.strip().lower()).strip("-")
    return slug or fallback


def _object(raw: object) -> Mapping[str, object]:
    return cast("dict[str, object]", raw) if isinstance(raw, dict) else {}


def _sequence(raw: object) -> Sequence[object]:
    return cast("list[object]", raw) if isinstance(raw, list) else ()


def _integer(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _decode(raw: object) -> object:
    """Upstream's embedded JSON, or nothing if it is not readable.

    A column that will not parse is one row's problem rather than the import's:
    the caller turns the ``None`` into a note and carries on.
    """

    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def _fields(entry: Mapping[str, object]) -> Mapping[str, object]:
    """Upstream's ``fields`` list, flattened to the name/value pairs it carries."""

    values: dict[str, object] = {}
    for item in _sequence(entry.get("fields")):
        field_entry = _object(item)
        name = _text(field_entry.get("name"))
        if name:
            values[name] = field_entry.get("value")
    return values


# Sonarr's SeriesType enum: standard series carry no numbering preference,
# daily series read dates, anime reads absolute numbers.
_SERIES_SHAPES: Mapping[int, InterpretationShape] = {
    1: InterpretationShape.DATED_EPISODE,
    2: InterpretationShape.ABSOLUTE_EPISODE,
}


def _quality_id(candidate: object) -> int | None:
    """The quality's upstream id from either serialization (see _quality_name)."""

    if isinstance(candidate, int) and not isinstance(candidate, bool):
        return candidate
    return _integer(_object(candidate).get("id"))


def _quality_name(source: str, candidate: object) -> str:
    """The quality's name from either serialization.

    Live database rows state ``"quality": 3`` — the bare upstream enum id —
    while API exports state ``"quality": {"id": 3, "name": "WEBDL-1080p"}``.
    """

    if isinstance(candidate, int) and not isinstance(candidate, bool):
        # The bare id is upstream's own quality enumeration, which the generated
        # asset already carries per surface (ADR-0028 Decision 1). The table
        # this used to keep by hand was byte-equal to the captured one.
        known = quality_row(source, candidate)
        return known.name if known is not None else ""
    return _text(_object(candidate).get("name"))


def _free_key(taken: set[str], slug: str, source: str, source_id: int) -> str:
    """The first unclaimed key for a new named thing.

    Sonarr and Radarr ship the same TRaSH names ('Anime Dual Audio' exists in
    both), so a bare name slug collides the moment both applications are
    imported into one host. The source name is the natural tiebreak; the
    upstream row id is the last resort.
    """

    if slug not in taken:
        return slug
    if f"{slug}-{source}" not in taken:
        return f"{slug}-{source}"
    candidate = f"{slug}-{source}-{source_id}"
    suffix = 2
    while candidate in taken:
        candidate = f"{slug}-{source}-{source_id}-{suffix}"
        suffix += 1
    return candidate


def _tv_aliases(
    title: str, year: int | None, scene_names: Sequence[TitleAlias]
) -> tuple[tuple[TitleAlias, ...], tuple[str, ...]]:
    """Alias bindings for one series, deduplicated against its own title, and
    what each mapping left out was.

    Releases routinely restate the year ('Transaction 2025 S01E01'), so the
    year-suffixed spelling is always an alias. Scene names come from upstream's
    scene mappings with the season each covers and the one its releases use. A
    scene season with no TVDB season is dropped: upstream reads such a name's
    numbers unchanged, and a series-wide alias does the same. A name mapped to
    several seasons keeps one alias for each; beside those, a mapping
    for the whole series, or a second for the same release season, would leave
    the season of a release uncertain and is left out.
    """

    own = normalize_title(title)
    candidates: list[TitleAlias] = []
    if year is not None:
        candidates.append(TitleAlias(f"{title} {year}"))
    candidates.extend(scene_names)
    mapped: dict[str, list[TitleAlias]] = {}
    for alias in candidates:
        key = alias_key(alias.title)
        if key and key != own:
            mapped.setdefault(key, []).append(alias)
    aliases: list[TitleAlias] = []
    dropped: list[str] = []
    for names in mapped.values():
        kept: dict[int, TitleAlias] = {}
        for alias in names:
            if alias.season is None:
                continue
            stated = alias.season if alias.scene_season is None else alias.scene_season
            first = kept.setdefault(stated, alias)
            if first.season != alias.season:
                dropped.append(
                    f"{alias.title!r} for season {alias.season} was dropped: its release "
                    f"season {stated} already means season {first.season}"
                )
        if kept and any(alias.season is None for alias in names):
            dropped.append(
                f"{names[0].title!r} for the whole series was dropped: it names single seasons too"
            )
        aliases.extend(kept.values() if kept else names[:1])
    return tuple(aliases), tuple(dropped)


def _movie_aliases(title: str, names: Sequence[str]) -> tuple[str, ...]:
    """Alias bindings for one movie, deduplicated against its own title."""

    return distinct_aliases(title, names)


def _has_table(database: Path, name: str) -> bool:
    """Whether the upstream database declares a table with this exact name."""

    rows = _read(
        database,
        "SELECT name FROM sqlite_master WHERE type = 'table'",
    )
    return any(row.get("name") == name for row in rows)


def _columns(database: Path, table: str) -> frozenset[str]:
    """Which columns one upstream table actually has.

    Upstream's schema moves between versions — a series carries an external id
    here that an older release never had — and selecting a column that is
    absent fails the whole query rather than the one field. Asking first turns
    a version difference into a field this import could not fill.
    """

    if not _has_table(database, table):
        return frozenset()
    rows = _read(database, f"PRAGMA table_info({table})")
    return frozenset(name for row in rows if isinstance(name := row.get("name"), str))


def _selection(available: frozenset[str], wanted: Sequence[str], prefix: str = "") -> str:
    """A select list naming every wanted column, NULL for the absent ones.

    The result set has the same shape either way, so one reader handles both
    schemas without asking which one it got.
    """

    return ", ".join(
        f"{prefix}{column}" if column in available else f"NULL AS {column}" for column in wanted
    )


def _season(value: object) -> int | None:
    """A scene mapping's season; upstream writes -1 for none."""

    season = _integer(value)
    return season if season is not None and season >= 0 else None


def _air_date(value: object) -> date | None:
    """Upstream's ``AirDate`` (``yyyy-MM-dd``, the local air date), when it has one."""

    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _flag(value: object) -> bool | None:
    """Upstream's 0/1 integer flag, or nothing when the column said nothing."""

    if isinstance(value, bool):
        return value
    return None if not isinstance(value, int) else value != 0


def _parse_instant(value: object) -> datetime | None:
    """One upstream timestamp as a UTC instant.

    Upstream writes these without an offset and means UTC, so a naive value is
    read as UTC rather than as the importing machine's local time.

    Not the CLI's ``_parse_instant``: this one reads whatever a foreign column
    held, answers None for anything unparseable rather than raising, tolerates
    the space-separated spelling upstream sometimes writes, and normalizes an
    offset it is given to UTC. A person typing a timestamp deserves the error.
    """

    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace(" ", "T"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _read(database: Path, statement: str) -> tuple[Mapping[str, object], ...]:
    """One query against an upstream database, with writing made impossible.

    ``mode=ro`` refuses every write, the journal work a migration would need
    included, so a mistake here is an error rather than a modification of the
    user's live application database.
    """

    if not database.is_file():
        raise LookupError(f"no such database: {database}")
    connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    try:
        connection.row_factory = sqlite3.Row
        try:
            rows = connection.execute(statement).fetchall()
        except sqlite3.Error as error:
            raise ValueError(f"upstream database is not readable: {error}") from None
        return tuple(dict(cast("Mapping[str, object]", row)) for row in rows)
    finally:
        connection.close()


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
        self._registry = profiles.registry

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
        self._import_formats(source, database, report)
        self._import_profiles(source, database, report)
        self._import_root_folders(source, database, report)
        self._import_naming(source, database, report)
        if source == SONARR:
            self._import_series(database, report)
        else:
            self._import_movies(database, report)
        return report

    # -------------------------------------------------------------- root folders

    def _import_root_folders(self, source: str, database: Path, report: ImportReport) -> None:
        """Upstream's root folders, one native record each (ADR-0026 Decision 1).

        Both applications can hold the same directory, so a folder already
        imported from the other one is reconciled onto its existing record
        rather than added a second time. The path is the folder's key and
        upstream has no label for it, so an imported folder is unnamed.
        """

        if not _has_table(database, "RootFolders"):
            report.note("root-folder", "the source declares no root folders")
            return
        for row in _read(database, "SELECT Id, Path FROM RootFolders ORDER BY Id"):
            source_id = _integer(row.get("Id"))
            path = normalize_root_path(_text(row.get("Path")))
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

    # ------------------------------------------------------------------- naming

    def _import_naming(self, source: str, database: Path, report: ImportReport) -> None:
        """Upstream's naming config, so the next import names files as upstream did.

        The table's columns are the API resource's properties in PascalCase;
        Radarr's rename switch may carry Sonarr's column name,
        ``RenameEpisodes``, so either is read. What Solarr cannot render or
        honour is noted, never a reason to fail the import (ADR-0050
        Decision 8). A source with no stored config leaves Solarr's naming as
        it is.
        """

        if not _has_table(database, "NamingConfig"):
            return
        rows = _read(database, "SELECT * FROM NamingConfig ORDER BY Id LIMIT 1")
        if not rows:
            return
        settings = {column[:1].lower() + column[1:]: value for column, value in rows[0].items()}
        if source == RADARR and "renameMovies" not in settings:
            settings["renameMovies"] = settings.get("renameEpisodes")
        for detail in adopt_naming(self._naming, source, settings):
            report.note("naming", detail)

    def _record_details(
        self, target: LibraryTarget, path: str, monitored: object, added: object
    ) -> None:
        """What upstream knows about where a target lives and how it treats it.

        A path upstream states but no imported root folder covers leaves the
        root null rather than inventing one: the directory is real, our record
        of which collection it belongs to is not.
        """

        self._details.record(
            TargetDetails(
                target,
                path or None,
                _flag(monitored) is not False,
                _parse_instant(added),
                self._folders.covering(path) if path else None,
            )
        )

    # ------------------------------------------------------------------ formats

    def _import_formats(self, source: str, database: Path, report: ImportReport) -> None:
        # Each application's formats judge the kind it manages: Sonarr's guide
        # and Radarr's define a format of one name differently.
        kind = SURFACE_KINDS[source]
        for row in _read(database, "SELECT Id, Name, Specifications FROM CustomFormats"):
            source_id = _integer(row.get("Id"))
            name = _text(row.get("Name"))
            if source_id is None or not name:
                report.note("custom-format", "row has no id or name", source_id)
                continue
            specifications, lost = self._specifications(source, source_id, row, report)
            if not specifications:
                report.note(
                    "custom-format",
                    f"{name!r} has no specification this host can express",
                    source_id,
                )
                continue
            slug = _slug(name, f"format-{source_id}")
            formats = self._formats.list()
            existing = self._mappings.resolve(
                source, "custom-format", source_id
            ) or self._recover_named(
                source,
                "custom-format",
                "custom format",
                source_id,
                name,
                slug,
                [(item.key, item.name) for item in formats if item.applies_to(kind)],
                report,
            )
            held = next((stored for stored in formats if stored.key == existing), None)
            if held is not None and not held.applies_to(kind):
                # Removed from this source's kind since it was imported (a
                # compat delete narrows a shared format): the other kinds keep
                # theirs, and this kind gets a new one.
                existing = None
            key = existing or _free_key({item.key for item in formats}, slug, source, source_id)
            # A format that lost a specification is stored disabled (ADR-0022
            # Decision 1). What is left of it is a weaker test than the one the
            # user wrote — it matches releases the original refused — and
            # scoring a library with it while the report says a condition was
            # dropped would be the silent weakening the ADR rules out. The
            # document is retained, so enabling it is the user's decision.
            item = CustomFormat(
                None, key, name, specifications, enabled=not lost, media_kinds=frozenset({kind})
            )
            if existing is None:
                self._formats.add(item)
            elif held is not None and held.media_kinds - {kind}:
                # Imported before formats had kinds, so other kinds judge it
                # too: this source's kind gets its own copy, scores and all,
                # rather than taking the format from the others.
                key = _free_key({stored.key for stored in formats}, slug, source, source_id)
                try:
                    self._formats.fork(existing, frozenset({kind}), replace(item, key=key))
                except ValueError as error:
                    # Another format of this name already judges the kind. One
                    # format is not worth the rest of the import.
                    report.note("custom-format", f"{name!r} left as it was: {error}", source_id)
                    continue
            else:
                self._formats.replace(item)
            self._mappings.remember(source, "custom-format", source_id, key)
            report.count("custom-format", existed=existing is not None)

    def _specifications(
        self,
        source: str,
        source_id: int,
        row: Mapping[str, object],
        report: ImportReport,
    ) -> tuple[tuple[Specification, ...], bool]:
        """Every specification this host can express, and whether any was lost.

        The flag is not derivable from the count: a format whose every
        specification translated and one that lost two of five both answer a
        non-empty tuple, and only the second must be stored disabled.
        """

        translated: list[Specification] = []
        lost = False
        for entry in _sequence(_decode(row.get("Specifications"))):
            item = _object(entry)
            # Live databases serialize each specification as its class name
            # plus a flat body; API exports carry ``implementation`` and a
            # ``fields`` list instead. Both are real inputs.
            body = _object(item.get("body"))
            if body:
                implementation = _text(item.get("type")) or "an unnamed specification"
                values: Mapping[str, object] = body
                flags: Mapping[str, object] = body
            else:
                implementation = _text(item.get("implementation")) or "an unnamed specification"
                values = _fields(item)
                flags = item
            read = read_specification(
                source,
                implementation,
                values,
                negate=flags.get("negate") is True,
                required=flags.get("required") is True,
            )
            if read.specification is None:
                report.note("custom-format", read.note, source_id)
                lost = True
                continue
            translated.append(read.specification)
        return tuple(translated), lost

    # ----------------------------------------------------------------- profiles

    def _import_profiles(self, source: str, database: Path, report: ImportReport) -> None:
        statement = (
            "SELECT Id, Name, Cutoff, Items, MinFormatScore, CutoffFormatScore, "
            "UpgradeAllowed, FormatItems FROM QualityProfiles"
        )
        for row in _read(database, statement):
            source_id = _integer(row.get("Id"))
            name = _text(row.get("Name"))
            if source_id is None or not name:
                report.note("quality-profile", "row has no id or name", source_id)
                continue
            groups, cutoff = self._groups(source, source_id, row, report)
            if not groups:
                report.note(
                    "quality-profile", f"{name!r} allows no quality this host defines", source_id
                )
                continue
            slug = _slug(name, f"profile-{source_id}")
            profiles = self._profiles.list()
            existing = self._mappings.resolve(
                source, "quality-profile", source_id
            ) or self._recover_named(
                source,
                "quality-profile",
                "quality profile",
                source_id,
                name,
                slug,
                [(item.key, item.name) for item in profiles if item.domain == VIDEO_DOMAIN],
                report,
            )
            key = existing or _free_key({item.key for item in profiles}, slug, source, source_id)
            profile = QualityProfile(
                None,
                key,
                name,
                groups,
                None,
                self._scores(source, source_id, row, report),
                _integer(row.get("MinFormatScore")) or 0,
                cutoff,
                _integer(row.get("CutoffFormatScore")) or 0,
                _integer(row.get("UpgradeAllowed")) != 0,
            )
            if existing is None:
                self._profiles.add(profile)
            else:
                # The source never saw a format of another media kind, so the
                # scores it leaves out for those are not scores it cleared, as
                # on the compat profile write.
                held = next((item for item in profiles if item.key == existing), None)
                if held is not None:
                    kind = SURFACE_KINDS[source]
                    unseen = {
                        item.key for item in self._formats.list() if not item.applies_to(kind)
                    }
                    kept = {
                        format_key: score
                        for format_key, score in held.format_scores.items()
                        if format_key in unseen
                    }
                    profile = replace(profile, format_scores={**kept, **profile.format_scores})
                self._profiles.replace(profile)
            self._mappings.remember(source, "quality-profile", source_id, key)
            report.count("quality-profile", existed=existing is not None)

    def _recover_named(
        self,
        source: str,
        kind: str,
        label: str,
        source_id: int,
        name: str,
        slug: str,
        records: Sequence[tuple[str, str]],
        report: ImportReport,
    ) -> str | None:
        """The key an earlier import gave this row, when its mapping was lost.

        Without the mapping a re-import would add a further copy beside the
        record it made before. A record is recovered only when it has the same
        name, a key ``_free_key`` could have given this row, and no mapping of
        any source claims it, so another application's record is never taken;
        the most source-specific key wins (``slug-source-id`` over
        ``slug-source`` over ``slug``). The caller then replaces it as it would
        a mapped re-import.

        Name and key cannot tell a lost mapping from a native record that
        happens to share both (a Recyclarr- or compat-created format), so this
        runs only when the operator opted in with ``recover_unmapped``. Each
        recovery is noted under the stable ``recovered`` kind, listing any other
        unclaimed key that also fit.
        """

        if not self._recover_unmapped:
            return None

        numbered = re.compile(rf"{re.escape(slug)}-{re.escape(source)}-{source_id}(?:-(\d+))?")
        candidates: list[tuple[int, int, str]] = []
        for key, record_name in records:
            if record_name != name:
                continue
            if match := numbered.fullmatch(key):
                tier, order = 0, int(match.group(1) or 1)
            elif key == f"{slug}-{source}":
                tier, order = 1, 0
            elif key == slug:
                tier, order = 2, 0
            else:
                continue
            if not self._mappings.claimed(kind, key):
                candidates.append((tier, order, key))
        if not candidates:
            return None
        candidates.sort()
        key = candidates[0][2]
        detail = f"recovered existing {label} {key} for {name!r}"
        if leftovers := [other for *_, other in candidates[1:]]:
            detail += f" (also unclaimed and left alone: {', '.join(leftovers)})"
        report.note("recovered", detail, source_id)
        return key

    def _groups(
        self, source: str, source_id: int, row: Mapping[str, object], report: ImportReport
    ) -> tuple[tuple[QualityGroup, ...], str | None]:
        """Upstream's ordered items, keeping the allowed ones this host defines.

        Upstream orders worst to best exactly as a profile does here, so the
        order survives untouched; what does not survive is a quality with no
        definition here, and that is reported rather than dropped in silence.
        """

        groups: list[QualityGroup] = []
        cutoff_id = _integer(row.get("Cutoff"))
        cutoff: str | None = None
        for entry in _sequence(_decode(row.get("Items"))):
            item = _object(entry)
            if item.get("allowed") is not True:
                continue
            members: list[str] = []
            for candidate in (item, *(_object(nested) for nested in _sequence(item.get("items")))):
                quality_name = _quality_name(source, candidate.get("quality"))
                if not quality_name:
                    continue
                definition_id = self._definition(quality_name)
                if definition_id is None:
                    report.note(
                        "quality-profile",
                        f"quality {quality_name!r} has no definition here",
                        source_id,
                    )
                elif definition_id not in members:
                    members.append(definition_id)
            if not members:
                continue
            groups.append(QualityGroup(tuple(members)))
            # Upstream's cutoff names either a group or a bare quality; either
            # way every member of the group it lands in has the rank it means.
            if cutoff_id is not None and cutoff is None and cutoff_id in self._identifiers(item):
                cutoff = members[0]
        if cutoff_id is not None and cutoff is None and groups:
            report.note(
                "quality-profile",
                f"cutoff {cutoff_id} is not among the qualities this host kept",
                source_id,
            )
        return tuple(groups), cutoff

    @staticmethod
    def _identifiers(item: Mapping[str, object]) -> frozenset[int]:
        """Every upstream id one profile item answers to.

        A group carries its own id and its members carry theirs, and upstream's
        cutoff may name any of them.
        """

        found = {_integer(item.get("id")), _quality_id(item.get("quality"))}
        for nested in _sequence(item.get("items")):
            found.add(_quality_id(_object(nested).get("quality")))
        return frozenset(identifier for identifier in found if identifier is not None)

    def _scores(
        self,
        source: str,
        source_id: int,
        row: Mapping[str, object],
        report: ImportReport,
    ) -> dict[str, int]:
        scores: dict[str, int] = {}
        for entry in _sequence(_decode(row.get("FormatItems"))):
            item = _object(entry)
            format_id = _integer(item.get("format"))
            score = _integer(item.get("score"))
            if format_id is None or score is None:
                continue
            key = self._mappings.resolve(source, "custom-format", format_id)
            if key is None:
                # A zero score for a format that was not imported changes
                # nothing, so only a real score is worth a note.
                if score != 0:
                    report.note(
                        "quality-profile",
                        f"score {score} names custom format {format_id}, which was not imported",
                        source_id,
                    )
                continue
            scores[key] = score
        return scores

    # ------------------------------------------------------------------ library

    def _import_series(self, database: Path, report: ImportReport) -> None:
        episodes = self._episodes(database)
        files = self._episode_files(database)
        scene_names = self._scene_names(database)
        selection = _selection(
            _columns(database, "Series"),
            (
                "Id",
                "Title",
                "TitleSlug",
                "SeriesType",
                "Year",
                "Path",
                "Monitored",
                "Added",
                "TvdbId",
                "TmdbId",
                "ImdbId",
                "QualityProfileId",
                "MonitorNewItems",
            ),
        )
        for row in _read(database, f"SELECT {selection} FROM Series ORDER BY Id"):
            source_id = _integer(row.get("Id"))
            title = _text(row.get("Title"))
            if source_id is None or not title:
                report.note("series", "row has no id or title", source_id)
                continue
            existing = self._mappings.resolve(SONARR, "series", source_id)
            tvdb_id = _integer(row.get("TvdbId"))
            if existing is None and self._adopt_native(
                SONARR,
                "series",
                "tv",
                source_id,
                title,
                self._library.tv_keys_by_tvdb("tv", tvdb_id) if tvdb_id else (),
                _text(row.get("Path")),
                self._upstream_episode_files(
                    episodes.get(source_id, ()), files, _text(row.get("Path"))
                ),
                report,
            ):
                continue
            key = existing or _slug(_text(row.get("TitleSlug")) or title, f"series-{source_id}")
            target = LibraryTarget("tv", key)
            aliases, dropped = _tv_aliases(
                title, _integer(row.get("Year")), scene_names.get(source_id, ())
            )
            for detail in dropped:
                report.note("series", f"{key}: alternative title {detail}", source_id)
            upstream = episodes.get(source_id, ())
            # Upstream metadata is not always clean: Family Guy's TVDB data
            # gives two episodes the same absolute number. An absolute number
            # is a locator here, so a repeat is dropped rather than imported
            # as an ambiguity.
            seen_absolutes: set[int] = set()
            records: list[EpisodeRecord] = []
            raw_scene: list[SceneNumber] = []
            for ep in upstream:
                absolutes: tuple[int, ...] = ()
                if ep.absolute is not None:
                    if ep.absolute in seen_absolutes:
                        report.note(
                            "series",
                            f"{key}/{ep.item_key} repeats absolute number {ep.absolute}, "
                            "which was dropped",
                            source_id,
                        )
                    else:
                        seen_absolutes.add(ep.absolute)
                        absolutes = (ep.absolute,)
                records.append(
                    EpisodeRecord(
                        MediaItem(target, ep.item_key),
                        ep.season,
                        ep.number,
                        absolute_numbers=absolutes,
                        air_date=ep.air_date,
                        title=ep.title,
                    )
                )
                if ep.scene is not None:
                    raw_scene.append(ep.scene)
            if existing is not None:
                records.extend(self._retained(target, records, report))
            if not records:
                report.note("series", f"{title!r} has no episode to import", source_id)
                continue
            imported_scene = select_differing_scene_numbers(records, raw_scene)
            scene_numbers: tuple[SceneNumber, ...] | None
            if existing is None:
                scene_numbers = imported_scene
            elif imported_scene:
                held_scene = self._library.tv_record(target).scene_numbers or ()
                scene_numbers = merge_scene_numbers(held_scene, imported_scene, episodes=records)
            else:
                scene_numbers = None
            record = TvRecord(
                target,
                title,
                aliases,
                tuple(records),
                preferred_shape=_SERIES_SHAPES.get(_integer(row.get("SeriesType")) or 0),
                tvdb_id=tvdb_id,
                tmdb_id=_integer(row.get("TmdbId")),
                imdb_id=_text(row.get("ImdbId")) or None,
                # Upstream stores 0 for an unknown year.
                year=_integer(row.get("Year")) or None,
                scene_numbers=scene_numbers,
            )
            if existing is None:
                self._library.add_tv(record)
            else:
                self._library.replace_tv(record)
            self._record_details(
                target, _text(row.get("Path")), row.get("Monitored"), row.get("Added")
            )
            # Sonarr v4's NewItemMonitorTypes: 0 is All, 1 is None. A v3
            # database has no column, and its series keep the default, All.
            new_items = _integer(row.get("MonitorNewItems"))
            if new_items is not None:
                self._details.set_monitor_new_items(target, new_items != 1)
            self._assign_profile(SONARR, "series", target, row.get("QualityProfileId"), report)
            self._mappings.remember(SONARR, "series", source_id, key)
            report.count("series", existed=existing is not None)
            for ep in upstream:
                self._details.monitor_item(
                    target, ep.item_key, monitored=_flag(ep.monitored) is not False
                )
                if ep.file_id is not None and ep.file_id in files:
                    self._record_file(SONARR, target, ep.item_key, files[ep.file_id], report)

    def _import_movies(self, database: Path, report: ImportReport) -> None:
        files = self._movie_files(database)
        alternative_names = self._alternative_movie_names(database)
        # Radarr's migration 207 moved the descriptive movie columns into
        # MovieMetadata; every live v4+ database has that table, while older
        # exports still carry the columns on Movies itself.
        movie_columns = _columns(database, "Movies")
        # Where the movie lives is on Movies in both schemas; only the
        # descriptive columns moved to MovieMetadata.
        located = ("Path", "Monitored", "Added", "QualityProfileId", "MinimumAvailability")
        if _has_table(database, "MovieMetadata"):
            statement = (
                "SELECT m.Id AS Id, meta.Title AS Title, meta.Year AS Year, "
                "meta.TmdbId AS TmdbId, meta.ImdbId AS ImdbId, "
                f"{_selection(movie_columns, located, 'm.')} "
                "FROM Movies m JOIN MovieMetadata meta ON meta.Id = m.MovieMetadataId "
                "ORDER BY m.Id"
            )
        else:
            statement = (
                "SELECT Id, Title, Year, TmdbId, ImdbId, "
                f"{_selection(movie_columns, located)} FROM Movies ORDER BY Id"
            )
        for row in _read(database, statement):
            source_id = _integer(row.get("Id"))
            title = _text(row.get("Title"))
            if source_id is None or not title:
                report.note("movie", "row has no id or title", source_id)
                continue
            existing = self._mappings.resolve(RADARR, "movie", source_id)
            tmdb_id = _integer(row.get("TmdbId"))
            if existing is None and self._adopt_native(
                RADARR,
                "movie",
                "movie",
                source_id,
                title,
                self._library.movie_keys_by_tmdb("movie", tmdb_id) if tmdb_id else (),
                _text(row.get("Path")),
                self._upstream_movie_file(files.get(source_id)),
                report,
            ):
                continue
            key = existing or self._free_movie_key(
                _slug(title, f"movie-{source_id}"), _integer(row.get("Year")), source_id
            )
            target = LibraryTarget("movie", key)
            record = MovieRecord(
                target,
                title,
                _movie_aliases(title, alternative_names.get(source_id, ())),
                _integer(row.get("Year")),
                (MovieEdition(MediaItem(target, "default"), is_default=True),),
                tmdb_id,
                _text(row.get("ImdbId")) or None,
                # Radarr stores `MovieStatusType` as its number; a value this
                # host does not know keeps the stored choice (ADR-0060).
                parse_radarr_minimum_availability(_integer(row.get("MinimumAvailability"))),
            )
            if existing is None:
                self._library.add_movie(record)
            else:
                self._library.replace_movie(record)
            self._record_details(
                target, _text(row.get("Path")), row.get("Monitored"), row.get("Added")
            )
            # A movie's one edition item carries the target's own monitored
            # state: upstream has nothing finer to say about it.
            self._details.monitor_item(
                target, "default", monitored=_flag(row.get("Monitored")) is not False
            )
            self._assign_profile(RADARR, "movie", target, row.get("QualityProfileId"), report)
            self._mappings.remember(RADARR, "movie", source_id, key)
            report.count("movie", existed=existing is not None)
            if source_id in files:
                self._record_file(RADARR, target, "default", files[source_id], report)

    def _assign_profile(
        self,
        source: str,
        kind: str,
        target: LibraryTarget,
        upstream_profile: object,
        report: ImportReport,
    ) -> None:
        """Bind a target to the profile upstream had it on.

        Profiles import before the library, so the upstream id resolves through
        the mapping the profile pass recorded. A target whose profile did not
        import keeps whatever it had, which for a fresh import is the host
        default — and says so, because a library silently judged by the wrong
        profile is the kind of drift dogfooding exists to catch.
        """

        profile_id = _integer(upstream_profile)
        if profile_id is None:
            return
        key = self._mappings.resolve(source, "quality-profile", profile_id)
        if key is None:
            report.note(
                kind,
                f"{target.key} names quality profile {profile_id}, which was not imported",
            )
            return
        self._profiles.assign(target, key)

    def _adopt_native(
        self,
        source: str,
        kind: str,
        owner: str,
        source_id: int,
        title: str,
        matches: Sequence[str],
        upstream_path: str,
        upstream_files: str | None,
        report: ImportReport,
    ) -> bool:
        """Settle an unmapped row onto the target this host already manages for it.

        A title added here natively shares its upstream twin's external id, and
        importing it again would give one work two targets. Only an exact,
        unique id match is adopted; several matches are reported and the row
        skipped, because merging into a guess is worse than a note.

        Adoption links rather than replaces. The native aggregate was built
        from a metadata provider with its own item keys, which this host's item
        files, item monitoring and compat ids are keyed on; the importer's
        ``default``/``sNNeNN`` catalog would orphan them. Its path, monitoring,
        profile and files are the host's current truth, so upstream's are only
        reported, and no file is moved. The link is remembered under its own
        mapping kind so a re-run adopts again instead of taking the replace path.

        A skip is noted under the stable ``ambiguous`` kind and every adoption
        under ``adopted``, naming the upstream files it did not record, so a
        cutover can stop and check.

        Returns whether the row was settled here (adopted or held back).
        """

        if not matches:
            return False
        if len(matches) > 1:
            report.note(
                "ambiguous",
                f"{title!r} matches {len(matches)} targets here ({', '.join(matches)}); "
                "it was skipped rather than merged into a guess",
                source_id,
            )
            return True
        key = matches[0]
        self._mappings.remember(source, f"adopted-{kind}", source_id, key)
        report.count(kind, existed=True)
        detail = (
            f"adopted native {owner}/{key} for {title!r}, keeping this host's catalog, "
            "path, monitoring, profile and files; source had "
            f"{upstream_files or 'no file'} (not recorded; nothing moved)"
        )
        details = self._details.get(LibraryTarget(owner, key))
        native_path = details.path if details is not None else None
        if upstream_path and upstream_path.rstrip("/") != (native_path or "").rstrip("/"):
            detail += f"; source path {upstream_path} differs from {native_path or 'none'}"
        report.note("adopted", detail, source_id)
        return True

    @staticmethod
    def _upstream_movie_file(upstream: Mapping[str, object] | None) -> str | None:
        """Upstream's file for one movie, described for an adoption note."""

        if upstream is None:
            return None
        root = _text(upstream.get("RootPath"))
        relative = _text(upstream.get("RelativePath"))
        return f"1 file at {PurePosixPath(root) / relative if root else relative}"

    @staticmethod
    def _upstream_episode_files(
        upstream: Sequence[_UpstreamEpisode],
        files: Mapping[int, Mapping[str, object]],
        path: str,
    ) -> str | None:
        """Upstream's episode files for one series, described for an adoption note."""

        count = len({ep.file_id for ep in upstream if ep.file_id in files})
        if not count:
            return None
        noun = "episode file" if count == 1 else "episode files"
        return f"{count} {noun} under {path or 'an unstated path'}"

    def _definition(self, name: str) -> str | None:
        """This host's definition id for an upstream quality name, if any."""

        return native_definition(self._registry, name)

    def _free_movie_key(self, slug: str, year: int | None, source_id: int) -> str:
        """The first unclaimed key for a new movie.

        Two different upstream movies can share a title (The Karate Kid, 1984
        and 2010), so a bare title slug is not a key. Year is the natural
        tiebreak; the upstream row id is the last resort.
        """

        taken = {record.target.key for record in self._library.movie_records("movie")}
        if slug not in taken:
            return slug
        if year is not None and f"{slug}-{year}" not in taken:
            return f"{slug}-{year}"
        candidate = f"{slug}-{source_id}"
        suffix = 2
        while candidate in taken:
            candidate = f"{slug}-{source_id}-{suffix}"
            suffix += 1
        return candidate

    def _retained(
        self,
        target: LibraryTarget,
        upstream: Sequence[EpisodeRecord],
        report: ImportReport,
    ) -> list[EpisodeRecord]:
        """Episodes this host holds that upstream no longer has.

        They are kept, not deleted: an import reconciles, and destroying local
        state because a source row vanished is not reconciling. A held episode
        whose season and number upstream now gives another key (a catalog
        refresh keys new episodes by provider id, ADR-0056) is the same
        episode, so it is not kept twice; a held absolute number upstream now
        uses is dropped from the kept episode.
        """

        known = {record.item.key for record in upstream}
        numbered = {(record.season, record.number) for record in upstream}
        absolutes = {
            (record.season, absolute) for record in upstream for absolute in record.absolute_numbers
        }
        retained: list[EpisodeRecord] = []
        for record in self._library.tv_record(target).episodes:
            if record.item.key in known:
                continue
            if (record.season, record.number) in numbered:
                report.note(
                    "series",
                    f"{target.key}/{record.item.key} is S{record.season}E{record.number} "
                    "in the source under another key, which replaces it",
                )
                continue
            record = replace(
                record,
                absolute_numbers=tuple(
                    absolute
                    for absolute in record.absolute_numbers
                    if (record.season, absolute) not in absolutes
                ),
            )
            retained.append(record)
            report.note(
                "series",
                f"{target.key}/{record.item.key} is no longer in the source and was kept",
            )
        return retained

    def _record_file(
        self,
        source: str,
        target: LibraryTarget,
        item_key: str,
        upstream: Mapping[str, object],
        report: ImportReport,
    ) -> None:
        quality = _object(_decode(upstream.get("Quality")))
        name = _quality_name(source, quality.get("quality"))
        definition_id = self._definition(name)
        relative = _text(upstream.get("RelativePath"))
        if definition_id is None:
            report.note(
                "item-file",
                f"the file at {relative or 'an unnamed path'} has quality "
                f"{name or 'unknown'!r}, which has no definition here",
            )
            return
        revision = _object(quality.get("revision"))
        root = _text(upstream.get("RootPath"))
        self._files.record(
            ItemFile(
                None,
                target,
                item_key,
                str(PurePosixPath(root) / relative) if root else relative,
                definition_id,
                Revision(
                    _integer(revision.get("version")) or 1,
                    _integer(revision.get("real")) or 0,
                    revision.get("isRepack") is True,
                ),
                _integer(upstream.get("Size")),
                # The score is recomputed from the retained title wherever it
                # matters, and upstream's arithmetic is not ours to inherit.
                0,
                _text(upstream.get("SceneName")) or PurePosixPath(relative).stem,
                # Upstream's ``DateAdded`` dates the file for RSS sync's propers, so a cut-over
                # library keeps its files' real ages.
                added=_parse_instant(upstream.get("DateAdded")),
            )
        )
        report.count("item-file", existed=False)

    @staticmethod
    def _scene_names(database: Path) -> Mapping[int, tuple[TitleAlias, ...]]:
        """Upstream's scene-mapping names for each series this database holds."""

        if not _has_table(database, "SceneMappings"):
            return {}
        grouped: dict[int, list[TitleAlias]] = {}
        selection = _selection(
            _columns(database, "SceneMappings"),
            ("SearchTerm", "SeasonNumber", "SceneSeasonNumber"),
            "sm.",
        )
        for row in _read(
            database,
            f"SELECT s.Id AS SeriesId, {selection} FROM SceneMappings sm "
            "JOIN Series s ON s.TvdbId = sm.TvdbId ORDER BY sm.Id",
        ):
            series_id = _integer(row.get("SeriesId"))
            name = _text(row.get("SearchTerm"))
            if series_id is None or not name:
                continue
            season = _season(row.get("SeasonNumber"))
            scene_season = None if season is None else _season(row.get("SceneSeasonNumber"))
            grouped.setdefault(series_id, []).append(TitleAlias(name, season, scene_season))
        return {series_id: tuple(names) for series_id, names in grouped.items()}

    @staticmethod
    def _alternative_movie_names(database: Path) -> Mapping[int, tuple[str, ...]]:
        """Upstream's alternative and translated titles for each movie."""

        if not _has_table(database, "MovieMetadata"):
            return {}
        grouped: dict[int, list[str]] = {}
        for table in ("AlternativeTitles", "MovieTranslations"):
            if not _has_table(database, table):
                continue
            for row in _read(
                database,
                f"SELECT m.Id AS MovieId, t.Title AS Title FROM {table} t "
                "JOIN Movies m ON m.MovieMetadataId = t.MovieMetadataId ORDER BY t.Id",
            ):
                movie_id = _integer(row.get("MovieId"))
                name = _text(row.get("Title"))
                if movie_id is None or not name:
                    continue
                grouped.setdefault(movie_id, []).append(name)
        return {movie_id: tuple(names) for movie_id, names in grouped.items()}

    @staticmethod
    def _episodes(database: Path) -> Mapping[int, tuple[_UpstreamEpisode, ...]]:
        grouped: dict[int, list[_UpstreamEpisode]] = {}
        selection = _selection(
            _columns(database, "Episodes"),
            (
                "SeriesId",
                "SeasonNumber",
                "EpisodeNumber",
                "AbsoluteEpisodeNumber",
                "EpisodeFileId",
                "Monitored",
                "AirDate",
                "Title",
                "SceneSeasonNumber",
                "SceneEpisodeNumber",
                "SceneAbsoluteEpisodeNumber",
                "UnverifiedSceneNumbering",
            ),
        )
        for row in _read(
            database,
            f"SELECT {selection} FROM Episodes ORDER BY SeriesId, SeasonNumber, EpisodeNumber",
        ):
            series_id = _integer(row.get("SeriesId"))
            season = _integer(row.get("SeasonNumber"))
            number = _integer(row.get("EpisodeNumber"))
            if series_id is None or season is None or number is None:
                continue
            item_key = f"s{season:02}e{number:02}"
            # Upstream leaves the file id at 0 for an episode with no file.
            file_id = _integer(row.get("EpisodeFileId")) or None
            grouped.setdefault(series_id, []).append(
                _UpstreamEpisode(
                    item_key=item_key,
                    season=season,
                    number=number,
                    absolute=_integer(row.get("AbsoluteEpisodeNumber")),
                    file_id=file_id,
                    monitored=row.get("Monitored"),
                    air_date=_air_date(row.get("AirDate")),
                    # The episode title Sonarr named files by.
                    title=_text(row.get("Title")),
                    scene=_upstream_scene_number(item_key, row),
                )
            )
        return {series_id: tuple(items) for series_id, items in grouped.items()}

    @staticmethod
    def _episode_files(database: Path) -> Mapping[int, Mapping[str, object]]:
        dated = _selection(_columns(database, "EpisodeFiles"), ("DateAdded",), "f.")
        rows = _read(
            database,
            f"SELECT f.Id, f.RelativePath, f.Size, f.Quality, f.SceneName, {dated}, "
            "s.Path AS RootPath FROM EpisodeFiles f LEFT JOIN Series s ON s.Id = f.SeriesId",
        )
        return {identifier: row for row in rows if (identifier := _integer(row.get("Id")))}

    @staticmethod
    def _movie_files(database: Path) -> Mapping[int, Mapping[str, object]]:
        dated = _selection(_columns(database, "MovieFiles"), ("DateAdded",), "f.")
        rows = _read(
            database,
            f"SELECT f.MovieId, f.RelativePath, f.Size, f.Quality, f.SceneName, {dated}, "
            "m.Path AS RootPath FROM MovieFiles f LEFT JOIN Movies m ON m.Id = f.MovieId",
        )
        return {identifier: row for row in rows if (identifier := _integer(row.get("MovieId")))}


@dataclass(frozen=True, slots=True)
class _UpstreamEpisode:
    item_key: str
    season: int
    number: int
    absolute: int | None
    file_id: int | None
    monitored: object
    air_date: date | None
    title: str
    scene: SceneNumber | None


def _upstream_scene_number(item_key: str, row: Mapping[str, object]) -> SceneNumber | None:
    """Sonarr's per-episode scene numbering, stored as TheXEM-sourced (ADR-0080)."""

    season = _integer(row.get("SceneSeasonNumber"))
    number = _integer(row.get("SceneEpisodeNumber"))
    raw_absolute = _integer(row.get("SceneAbsoluteEpisodeNumber"))
    if (
        season is None
        or number is None
        or season < 0
        or number < 0
        or (season == 0 and number == 0)
    ):
        season, number = None, None
    absolute = raw_absolute if raw_absolute is not None and raw_absolute > 0 else None
    if season is None and absolute is None:
        return None
    return SceneNumber(
        item_key,
        season,
        number,
        absolute,
        source="thexem",
        unverified=_flag(row.get("UnverifiedSceneNumbering")) is True,
    )
