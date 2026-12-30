"""Read-only SQLite access and row parsers for Sonarr and Radarr imports."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import cast

from solarr.media import SceneNumber, TitleAlias, alias_key, distinct_aliases
from solarr_parser import InterpretationShape, normalize_title

from .qualities import row as quality_row

_SLUG = re.compile(r"[^a-z0-9]+")

# Sonarr's SeriesType enum: standard series carry no numbering preference,
# daily series read dates, anime reads absolute numbers.
SERIES_SHAPES: Mapping[int, InterpretationShape] = {
    1: InterpretationShape.DATED_EPISODE,
    2: InterpretationShape.ABSOLUTE_EPISODE,
}


@dataclass(frozen=True, slots=True)
class UpstreamEpisode:
    item_key: str
    season: int
    number: int
    absolute: int | None
    file_id: int | None
    monitored: object
    air_date: date | None
    title: str
    scene: SceneNumber | None


def slug(value: str, fallback: str) -> str:
    cleaned = _SLUG.sub("-", value.strip().lower()).strip("-")
    return cleaned or fallback


def as_object(raw: object) -> Mapping[str, object]:
    return cast("dict[str, object]", raw) if isinstance(raw, dict) else {}


def as_sequence(raw: object) -> Sequence[object]:
    return cast("list[object]", raw) if isinstance(raw, list) else ()


def as_integer(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def as_text(value: object) -> str:
    return value if isinstance(value, str) else ""


def decode_json(raw: object) -> object:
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


def fields_map(entry: Mapping[str, object]) -> Mapping[str, object]:
    """Upstream's ``fields`` list, flattened to the name/value pairs it carries."""

    values: dict[str, object] = {}
    for item in as_sequence(entry.get("fields")):
        field_entry = as_object(item)
        name = as_text(field_entry.get("name"))
        if name:
            values[name] = field_entry.get("value")
    return values


def quality_id(candidate: object) -> int | None:
    """The quality's upstream id from either serialization (see quality_name)."""

    if isinstance(candidate, int) and not isinstance(candidate, bool):
        return candidate
    return as_integer(as_object(candidate).get("id"))


def quality_name(source: str, candidate: object) -> str:
    """The quality's name from either serialization.

    Live database rows state ``"quality": 3`` — the bare upstream enum id —
    while API exports state ``"quality": {"id": 3, "name": "WEBDL-1080p"}``.
    """

    if isinstance(candidate, int) and not isinstance(candidate, bool):
        # The bare id is upstream's own quality enumeration, which the generated
        # asset already carries per surface (ADR-0028 Decision 1).
        known = quality_row(source, candidate)
        return known.name if known is not None else ""
    return as_text(as_object(candidate).get("name"))


def free_key(taken: set[str], base_slug: str, source: str, source_id: int) -> str:
    """The first unclaimed key for a new named thing.

    Sonarr and Radarr ship the same TRaSH names ('Anime Dual Audio' exists in
    both), so a bare name slug collides the moment both applications are
    imported into one host. The source name is the natural tiebreak; the
    upstream row id is the last resort.
    """

    if base_slug not in taken:
        return base_slug
    if f"{base_slug}-{source}" not in taken:
        return f"{base_slug}-{source}"
    candidate = f"{base_slug}-{source}-{source_id}"
    suffix = 2
    while candidate in taken:
        candidate = f"{base_slug}-{source}-{source_id}-{suffix}"
        suffix += 1
    return candidate


def tv_aliases(
    title: str, year: int | None, scene_names: Sequence[TitleAlias]
) -> tuple[tuple[TitleAlias, ...], tuple[str, ...]]:
    """Alias bindings for one series, deduplicated against its own title, and
    what each mapping left out was."""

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


def movie_aliases(title: str, names: Sequence[str]) -> tuple[str, ...]:
    """Alias bindings for one movie, deduplicated against its own title."""

    return distinct_aliases(title, names)


def has_table(database: Path, name: str) -> bool:
    """Whether the upstream database declares a table with this exact name."""

    rows = read(database, "SELECT name FROM sqlite_master WHERE type = 'table'")
    return any(row.get("name") == name for row in rows)


def columns(database: Path, table: str) -> frozenset[str]:
    """Which columns one upstream table actually has."""

    if not has_table(database, table):
        return frozenset()
    rows = read(database, f"PRAGMA table_info({table})")
    return frozenset(name for row in rows if isinstance(name := row.get("name"), str))


def selection(available: frozenset[str], wanted: Sequence[str], prefix: str = "") -> str:
    """A select list naming every wanted column, NULL for the absent ones."""

    return ", ".join(
        f"{prefix}{column}" if column in available else f"NULL AS {column}" for column in wanted
    )


def season_number(value: object) -> int | None:
    """A scene mapping's season; upstream writes -1 for none."""

    season = as_integer(value)
    return season if season is not None and season >= 0 else None


def air_date(value: object) -> date | None:
    """Upstream's ``AirDate`` (``yyyy-MM-dd``, the local air date), when it has one."""

    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def as_flag(value: object) -> bool | None:
    """Upstream's 0/1 integer flag, or nothing when the column said nothing."""

    if isinstance(value, bool):
        return value
    return None if not isinstance(value, int) else value != 0


def parse_instant(value: object) -> datetime | None:
    """One upstream timestamp as a UTC instant.

    Upstream writes these without an offset and means UTC, so a naive value is
    read as UTC rather than as the importing machine's local time.
    """

    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace(" ", "T"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def read(database: Path, statement: str) -> tuple[Mapping[str, object], ...]:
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


def upstream_scene_number(item_key: str, row: Mapping[str, object]) -> SceneNumber | None:
    """Sonarr's per-episode scene numbering, stored as TheXEM-sourced (ADR-0080)."""

    season = as_integer(row.get("SceneSeasonNumber"))
    number = as_integer(row.get("SceneEpisodeNumber"))
    raw_absolute = as_integer(row.get("SceneAbsoluteEpisodeNumber"))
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
        unverified=as_flag(row.get("UnverifiedSceneNumbering")) is True,
    )


def read_scene_names(database: Path) -> Mapping[int, tuple[TitleAlias, ...]]:
    """Upstream's scene-mapping names for each series this database holds."""

    if not has_table(database, "SceneMappings"):
        return {}
    grouped: dict[int, list[TitleAlias]] = {}
    selected = selection(
        columns(database, "SceneMappings"),
        ("SearchTerm", "SeasonNumber", "SceneSeasonNumber"),
        "sm.",
    )
    for row in read(
        database,
        f"SELECT s.Id AS SeriesId, {selected} FROM SceneMappings sm "
        "JOIN Series s ON s.TvdbId = sm.TvdbId ORDER BY sm.Id",
    ):
        series_id = as_integer(row.get("SeriesId"))
        name = as_text(row.get("SearchTerm"))
        if series_id is None or not name:
            continue
        season = season_number(row.get("SeasonNumber"))
        scene_season = None if season is None else season_number(row.get("SceneSeasonNumber"))
        grouped.setdefault(series_id, []).append(TitleAlias(name, season, scene_season))
    return {series_id: tuple(names) for series_id, names in grouped.items()}


def read_alternative_movie_names(database: Path) -> Mapping[int, tuple[str, ...]]:
    """Upstream's alternative and translated titles for each movie."""

    if not has_table(database, "MovieMetadata"):
        return {}
    grouped: dict[int, list[str]] = {}
    for table in ("AlternativeTitles", "MovieTranslations"):
        if not has_table(database, table):
            continue
        for row in read(
            database,
            f"SELECT m.Id AS MovieId, t.Title AS Title FROM {table} t "
            "JOIN Movies m ON m.MovieMetadataId = t.MovieMetadataId ORDER BY t.Id",
        ):
            movie_id = as_integer(row.get("MovieId"))
            name = as_text(row.get("Title"))
            if movie_id is None or not name:
                continue
            grouped.setdefault(movie_id, []).append(name)
    return {movie_id: tuple(names) for movie_id, names in grouped.items()}


def read_episodes(database: Path) -> Mapping[int, tuple[UpstreamEpisode, ...]]:
    grouped: dict[int, list[UpstreamEpisode]] = {}
    selected = selection(
        columns(database, "Episodes"),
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
    for row in read(
        database,
        f"SELECT {selected} FROM Episodes ORDER BY SeriesId, SeasonNumber, EpisodeNumber",
    ):
        series_id = as_integer(row.get("SeriesId"))
        season = as_integer(row.get("SeasonNumber"))
        number = as_integer(row.get("EpisodeNumber"))
        if series_id is None or season is None or number is None:
            continue
        item_key = f"s{season:02}e{number:02}"
        # Upstream leaves the file id at 0 for an episode with no file.
        file_id = as_integer(row.get("EpisodeFileId")) or None
        grouped.setdefault(series_id, []).append(
            UpstreamEpisode(
                item_key=item_key,
                season=season,
                number=number,
                absolute=as_integer(row.get("AbsoluteEpisodeNumber")),
                file_id=file_id,
                monitored=row.get("Monitored"),
                air_date=air_date(row.get("AirDate")),
                # The episode title Sonarr named files by.
                title=as_text(row.get("Title")),
                scene=upstream_scene_number(item_key, row),
            )
        )
    return {series_id: tuple(items) for series_id, items in grouped.items()}


def read_episode_files(database: Path) -> Mapping[int, Mapping[str, object]]:
    dated = selection(columns(database, "EpisodeFiles"), ("DateAdded",), "f.")
    rows = read(
        database,
        f"SELECT f.Id, f.RelativePath, f.Size, f.Quality, f.SceneName, {dated}, "
        "s.Path AS RootPath FROM EpisodeFiles f LEFT JOIN Series s ON s.Id = f.SeriesId",
    )
    return {identifier: row for row in rows if (identifier := as_integer(row.get("Id")))}


def read_movie_files(database: Path) -> Mapping[int, Mapping[str, object]]:
    dated = selection(columns(database, "MovieFiles"), ("DateAdded",), "f.")
    rows = read(
        database,
        f"SELECT f.MovieId, f.RelativePath, f.Size, f.Quality, f.SceneName, {dated}, "
        "m.Path AS RootPath FROM MovieFiles f LEFT JOIN Movies m ON m.Id = f.MovieId",
    )
    return {identifier: row for row in rows if (identifier := as_integer(row.get("MovieId")))}
