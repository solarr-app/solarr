"""Series, movie, adoption, and file import passes for Sonarr and Radarr."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

from solarr.acquisition.upgrades import ItemFileService
from solarr.files.records import ItemFile
from solarr.library.scene_numbering import merge_scene_numbers, select_differing_scene_numbers
from solarr.library.service import LibraryDetailService, RootFolderService
from solarr.media import (
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieRecord,
    SceneNumber,
    TvRecord,
)
from solarr.policy.profiles import QualityProfileService
from solarr.storage.database import LibraryStore
from solarr.storage.details import TargetDetails
from solarr.storage.imports import ImportMappingStore
from solarr_parser import Revision

from ._import_quality import ImportReportSink
from ._import_source import (
    SERIES_SHAPES,
    UpstreamEpisode,
    as_flag,
    as_integer,
    as_object,
    as_text,
    columns,
    decode_json,
    has_table,
    movie_aliases,
    parse_instant,
    quality_name,
    read,
    read_alternative_movie_names,
    read_episode_files,
    read_episodes,
    read_movie_files,
    read_scene_names,
    selection,
    slug,
    tv_aliases,
)
from .library import parse_radarr_minimum_availability
from .qualities import native_definition


@dataclass(frozen=True, slots=True)
class LibraryImportServices:
    """Host services used by the library import passes."""

    library: LibraryStore
    profiles: QualityProfileService
    files: ItemFileService
    mappings: ImportMappingStore
    folders: RootFolderService
    details: LibraryDetailService


def import_series(
    services: LibraryImportServices,
    source: str,
    database: Path,
    report: ImportReportSink,
) -> None:
    episodes = read_episodes(database)
    files = read_episode_files(database)
    scene_names = read_scene_names(database)
    selected = selection(
        columns(database, "Series"),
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
    for row in read(database, f"SELECT {selected} FROM Series ORDER BY Id"):
        source_id = as_integer(row.get("Id"))
        title = as_text(row.get("Title"))
        if source_id is None or not title:
            report.note("series", "row has no id or title", source_id)
            continue
        existing = services.mappings.resolve(source, "series", source_id)
        tvdb_id = as_integer(row.get("TvdbId"))
        if existing is None and _adopt_native(
            services,
            source,
            "series",
            "tv",
            source_id,
            title,
            services.library.tv_keys_by_tvdb("tv", tvdb_id) if tvdb_id else (),
            as_text(row.get("Path")),
            _upstream_episode_files(episodes.get(source_id, ()), files, as_text(row.get("Path"))),
            report,
        ):
            continue
        key = existing or slug(as_text(row.get("TitleSlug")) or title, f"series-{source_id}")
        target = LibraryTarget("tv", key)
        aliases, dropped = tv_aliases(
            title, as_integer(row.get("Year")), scene_names.get(source_id, ())
        )
        for detail in dropped:
            report.note("series", f"{key}: alternative title {detail}", source_id)
        upstream = episodes.get(source_id, ())
        # Upstream metadata is not always clean: Family Guy's TVDB data gives
        # two episodes the same absolute number. An absolute number is a
        # locator here, so a repeat is dropped rather than imported as an
        # ambiguity.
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
            records.extend(_retained(services.library, target, records, report))
        if not records:
            report.note("series", f"{title!r} has no episode to import", source_id)
            continue
        imported_scene = select_differing_scene_numbers(records, raw_scene)
        scene_numbers: tuple[SceneNumber, ...] | None
        if existing is None:
            scene_numbers = imported_scene
        elif imported_scene:
            held_scene = services.library.tv_record(target).scene_numbers or ()
            scene_numbers = merge_scene_numbers(held_scene, imported_scene, episodes=records)
        else:
            scene_numbers = None
        record = TvRecord(
            target,
            title,
            aliases,
            tuple(records),
            preferred_shape=SERIES_SHAPES.get(as_integer(row.get("SeriesType")) or 0),
            tvdb_id=tvdb_id,
            tmdb_id=as_integer(row.get("TmdbId")),
            imdb_id=as_text(row.get("ImdbId")) or None,
            # Upstream stores 0 for an unknown year.
            year=as_integer(row.get("Year")) or None,
            scene_numbers=scene_numbers,
        )
        if existing is None:
            services.library.add_tv(record)
        else:
            services.library.replace_tv(record)
        _record_details(
            services, target, as_text(row.get("Path")), row.get("Monitored"), row.get("Added")
        )
        # Sonarr v4's NewItemMonitorTypes: 0 is All, 1 is None. A v3 database
        # has no column, and its series keep the default, All.
        new_items = as_integer(row.get("MonitorNewItems"))
        if new_items is not None:
            services.details.set_monitor_new_items(target, new_items != 1)
        _assign_profile(services, source, "series", target, row.get("QualityProfileId"), report)
        services.mappings.remember(source, "series", source_id, key)
        report.count("series", existed=existing is not None)
        for ep in upstream:
            services.details.monitor_item(
                target, ep.item_key, monitored=as_flag(ep.monitored) is not False
            )
            if ep.file_id is not None and ep.file_id in files:
                _record_file(services, source, target, ep.item_key, files[ep.file_id], report)


def import_movies(
    services: LibraryImportServices,
    source: str,
    database: Path,
    report: ImportReportSink,
) -> None:
    files = read_movie_files(database)
    alternative_names = read_alternative_movie_names(database)
    # Radarr's migration 207 moved the descriptive movie columns into
    # MovieMetadata; every live v4+ database has that table, while older
    # exports still carry the columns on Movies itself.
    movie_columns = columns(database, "Movies")
    located = ("Path", "Monitored", "Added", "QualityProfileId", "MinimumAvailability")
    if has_table(database, "MovieMetadata"):
        statement = (
            "SELECT m.Id AS Id, meta.Title AS Title, meta.Year AS Year, "
            "meta.TmdbId AS TmdbId, meta.ImdbId AS ImdbId, "
            f"{selection(movie_columns, located, 'm.')} "
            "FROM Movies m JOIN MovieMetadata meta ON meta.Id = m.MovieMetadataId "
            "ORDER BY m.Id"
        )
    else:
        statement = (
            "SELECT Id, Title, Year, TmdbId, ImdbId, "
            f"{selection(movie_columns, located)} FROM Movies ORDER BY Id"
        )
    for row in read(database, statement):
        source_id = as_integer(row.get("Id"))
        title = as_text(row.get("Title"))
        if source_id is None or not title:
            report.note("movie", "row has no id or title", source_id)
            continue
        existing = services.mappings.resolve(source, "movie", source_id)
        tmdb_id = as_integer(row.get("TmdbId"))
        if existing is None and _adopt_native(
            services,
            source,
            "movie",
            "movie",
            source_id,
            title,
            services.library.movie_keys_by_tmdb("movie", tmdb_id) if tmdb_id else (),
            as_text(row.get("Path")),
            _upstream_movie_file(files.get(source_id)),
            report,
        ):
            continue
        key = existing or _free_movie_key(
            services.library,
            slug(title, f"movie-{source_id}"),
            as_integer(row.get("Year")),
            source_id,
        )
        target = LibraryTarget("movie", key)
        record = MovieRecord(
            target,
            title,
            movie_aliases(title, alternative_names.get(source_id, ())),
            as_integer(row.get("Year")),
            (MovieEdition(MediaItem(target, "default"), is_default=True),),
            tmdb_id,
            as_text(row.get("ImdbId")) or None,
            # Radarr stores `MovieStatusType` as its number; a value this host
            # does not know keeps the stored choice (ADR-0060).
            parse_radarr_minimum_availability(as_integer(row.get("MinimumAvailability"))),
        )
        if existing is None:
            services.library.add_movie(record)
        else:
            services.library.replace_movie(record)
        _record_details(
            services, target, as_text(row.get("Path")), row.get("Monitored"), row.get("Added")
        )
        # A movie's one edition item carries the target's own monitored state:
        # upstream has nothing finer to say about it.
        services.details.monitor_item(
            target, "default", monitored=as_flag(row.get("Monitored")) is not False
        )
        _assign_profile(services, source, "movie", target, row.get("QualityProfileId"), report)
        services.mappings.remember(source, "movie", source_id, key)
        report.count("movie", existed=existing is not None)
        if source_id in files:
            _record_file(services, source, target, "default", files[source_id], report)


def _record_details(
    services: LibraryImportServices,
    target: LibraryTarget,
    path: str,
    monitored: object,
    added: object,
) -> None:
    services.details.record(
        TargetDetails(
            target,
            path or None,
            as_flag(monitored) is not False,
            parse_instant(added),
            services.folders.covering(path) if path else None,
        )
    )


def _assign_profile(
    services: LibraryImportServices,
    source: str,
    kind: str,
    target: LibraryTarget,
    upstream_profile: object,
    report: ImportReportSink,
) -> None:
    profile_id = as_integer(upstream_profile)
    if profile_id is None:
        return
    key = services.mappings.resolve(source, "quality-profile", profile_id)
    if key is None:
        report.note(
            kind,
            f"{target.key} names quality profile {profile_id}, which was not imported",
        )
        return
    services.profiles.assign(target, key)


def _adopt_native(
    services: LibraryImportServices,
    source: str,
    kind: str,
    owner: str,
    source_id: int,
    title: str,
    matches: Sequence[str],
    upstream_path: str,
    upstream_files: str | None,
    report: ImportReportSink,
) -> bool:
    """Settle an unmapped row onto the target this host already manages for it."""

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
    services.mappings.remember(source, f"adopted-{kind}", source_id, key)
    report.count(kind, existed=True)
    detail = (
        f"adopted native {owner}/{key} for {title!r}, keeping this host's catalog, "
        "path, monitoring, profile and files; source had "
        f"{upstream_files or 'no file'} (not recorded; nothing moved)"
    )
    details = services.details.get(LibraryTarget(owner, key))
    native_path = details.path if details is not None else None
    if upstream_path and upstream_path.rstrip("/") != (native_path or "").rstrip("/"):
        detail += f"; source path {upstream_path} differs from {native_path or 'none'}"
    report.note("adopted", detail, source_id)
    return True


def _upstream_movie_file(upstream: Mapping[str, object] | None) -> str | None:
    if upstream is None:
        return None
    root = as_text(upstream.get("RootPath"))
    relative = as_text(upstream.get("RelativePath"))
    return f"1 file at {PurePosixPath(root) / relative if root else relative}"


def _upstream_episode_files(
    upstream: Sequence[UpstreamEpisode],
    files: Mapping[int, Mapping[str, object]],
    path: str,
) -> str | None:
    count = len({ep.file_id for ep in upstream if ep.file_id in files})
    if not count:
        return None
    noun = "episode file" if count == 1 else "episode files"
    return f"{count} {noun} under {path or 'an unstated path'}"


def _free_movie_key(library: LibraryStore, base_slug: str, year: int | None, source_id: int) -> str:
    taken = {record.target.key for record in library.movie_records("movie")}
    if base_slug not in taken:
        return base_slug
    if year is not None and f"{base_slug}-{year}" not in taken:
        return f"{base_slug}-{year}"
    candidate = f"{base_slug}-{source_id}"
    suffix = 2
    while candidate in taken:
        candidate = f"{base_slug}-{source_id}-{suffix}"
        suffix += 1
    return candidate


def _retained(
    library: LibraryStore,
    target: LibraryTarget,
    upstream: Sequence[EpisodeRecord],
    report: ImportReportSink,
) -> list[EpisodeRecord]:
    """Episodes this host holds that upstream no longer has."""

    known = {record.item.key for record in upstream}
    numbered = {(record.season, record.number) for record in upstream}
    absolutes = {
        (record.season, absolute) for record in upstream for absolute in record.absolute_numbers
    }
    retained: list[EpisodeRecord] = []
    for record in library.tv_record(target).episodes:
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
    services: LibraryImportServices,
    source: str,
    target: LibraryTarget,
    item_key: str,
    upstream: Mapping[str, object],
    report: ImportReportSink,
) -> None:
    quality = as_object(decode_json(upstream.get("Quality")))
    name = quality_name(source, quality.get("quality"))
    definition_id = native_definition(services.profiles.registry, name)
    relative = as_text(upstream.get("RelativePath"))
    if definition_id is None:
        report.note(
            "item-file",
            f"the file at {relative or 'an unnamed path'} has quality "
            f"{name or 'unknown'!r}, which has no definition here",
        )
        return
    revision = as_object(quality.get("revision"))
    root = as_text(upstream.get("RootPath"))
    services.files.record(
        ItemFile(
            None,
            target,
            item_key,
            str(PurePosixPath(root) / relative) if root else relative,
            definition_id,
            Revision(
                as_integer(revision.get("version")) or 1,
                as_integer(revision.get("real")) or 0,
                revision.get("isRepack") is True,
            ),
            as_integer(upstream.get("Size")),
            # The score is recomputed from the retained title wherever it
            # matters, and upstream's arithmetic is not ours to inherit.
            0,
            as_text(upstream.get("SceneName")) or PurePosixPath(relative).stem,
            # Upstream's ``DateAdded`` dates the file for RSS sync's propers, so
            # a cut-over library keeps its files' real ages.
            added=parse_instant(upstream.get("DateAdded")),
        )
    )
    report.count("item-file", existed=False)
