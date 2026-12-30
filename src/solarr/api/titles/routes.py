"""Movie and series records, and a series' aliases."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from pathlib import PurePosixPath
from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, StringConstraints

from solarr.accounts.service import Principal
from solarr.api.kernel import LibraryManage, LibraryRead, Runtime, RuntimeDep, problem
from solarr.api.titles.models import (
    MovieResponse,
    SeriesAliasesResponse,
    SeriesResponse,
    SeriesSceneNumbersResponse,
    TitleRemovedResponse,
)
from solarr.api.titles.payloads import movie_payload, series_payload
from solarr.events import EventBus, TargetAdded
from solarr.media import (
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MinimumAvailability,
    MovieEdition,
    MovieRecord,
    SceneNumber,
    SceneNumberSource,
    TitleAlias,
    TvRecord,
    with_edited_aliases,
)
from solarr.storage.details import TargetDetails
from solarr.storage.folders import normalize_root_path
from solarr_parser import InterpretationShape


class EditionBody(BaseModel):
    key: str
    aliases: list[str] = Field(default_factory=list)
    is_default: bool = False


class DetailsBody(BaseModel):
    """Where a target lives and how the host should treat it."""

    path: str | None = None
    monitored: bool = True
    # Omitted on a create means "now"; omitted on an update keeps whatever the
    # target was added at, because an edit is not a re-addition.
    added: datetime | None = None
    #: The path of the root folder the target sits under (a folder's key).
    root_folder: str | None = None


class MovieBody(BaseModel):
    key: str
    title: str
    aliases: list[str] = Field(default_factory=list)
    year: int | None = None
    tmdb_id: int | None = None
    imdb_id: str | None = None
    #: Omitted keeps the stored choice, or takes upstream's default on create.
    minimum_availability: MinimumAvailability | None = None
    details: DetailsBody | None = None
    editions: list[EditionBody]


class AliasBody(BaseModel):
    title: str
    season: int | None = None
    #: The season its releases number ``season`` as, where that differs.
    scene_season: int | None = None


class EditedAliasBody(BaseModel):
    """A title a person typed: trimmed, and bounded as a provider's are not."""

    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
    season: int | None = None
    #: The season its releases number ``season`` as, where that differs.
    scene_season: int | None = None


class SeriesAliasesBody(BaseModel):
    """Every alternative title a series goes by; the list replaces the held one."""

    aliases: Annotated[list[EditedAliasBody], Field(max_length=100)]


class SceneNumberBody(BaseModel):
    """How release names number one episode: a season with a number, an
    absolute number, or both."""

    episode: str
    season: int | None = None
    number: int | None = None
    absolute: int | None = None
    #: Optional provenance: ``thexem`` stays ``thexem`` only when unchanged from
    #: the series' held TheXEM entry; omitted or changed rows are stored as
    #: ``manual`` so refreshes keep them (ADR-0080).
    source: SceneNumberSource | None = None


class SeriesSceneNumbersBody(BaseModel):
    """Every episode's scene numbering; the list replaces the held one."""

    scene_numbers: Annotated[list[SceneNumberBody], Field(max_length=5000)]


class EpisodeBody(BaseModel):
    key: str
    season: int
    number: int
    # The locators the claim matcher reads an interpretation against: a dated
    # series is found by air date and part, an absolute-numbered one by its
    # absolute locators. Omitting them leaves the episode addressable by season
    # and number alone, which is what a standard series wants.
    air_date: date | None = None
    absolute_numbers: list[int] = Field(default_factory=list)
    special_absolute_numbers: list[float] = Field(default_factory=list)
    daily_part: int = 0
    # None leaves the item's recorded state alone, which is what lets an update
    # restate the episodes without resetting what the host monitors.
    monitored: bool | None = None


class SeriesBody(BaseModel):
    key: str
    title: str
    aliases: list[AliasBody] = Field(default_factory=list)
    preferred_shape: str | None = None
    tvdb_id: int | None = None
    tmdb_id: int | None = None
    imdb_id: str | None = None
    details: DetailsBody | None = None
    episodes: list[EpisodeBody]


def _movie(body: MovieBody) -> MovieRecord:
    target = LibraryTarget("movie", body.key)
    return MovieRecord(
        target,
        body.title,
        tuple(body.aliases),
        body.year,
        tuple(
            MovieEdition(MediaItem(target, edition.key), tuple(edition.aliases), edition.is_default)
            for edition in body.editions
        ),
        body.tmdb_id,
        body.imdb_id,
        body.minimum_availability,
    )


def _series(body: SeriesBody) -> TvRecord:
    target = LibraryTarget("tv", body.key)
    return TvRecord(
        target,
        body.title,
        tuple(TitleAlias(alias.title, alias.season, alias.scene_season) for alias in body.aliases),
        tuple(
            EpisodeRecord(
                MediaItem(target, episode.key),
                episode.season,
                episode.number,
                tuple(episode.absolute_numbers),
                tuple(episode.special_absolute_numbers),
                episode.air_date,
                episode.daily_part,
            )
            for episode in body.episodes
        ),
        InterpretationShape(body.preferred_shape) if body.preferred_shape is not None else None,
        body.tvdb_id,
        body.tmdb_id,
        body.imdb_id,
    )


def _details(
    host: Runtime, target: LibraryTarget, body: DetailsBody | None, *, created: bool
) -> None:
    """Apply the details a write states, leaving the rest of them alone.

    A create always records, even through a body that mentions none. An update
    through a body without a ``details`` object states nothing and keeps what
    the target already had — which is the point of keying these on the opaque
    target rather than on the aggregate the update replaces.
    """

    if body is None and not created:
        return
    stated = body if body is not None else DetailsBody()
    host.details.record(
        TargetDetails(target, stated.path, stated.monitored, stated.added, stated.root_folder),
        created=created,
    )


def _require_root_folder(host: Runtime, body: DetailsBody | None, principal: Principal) -> None:
    """Refuse an unknown root folder, or a path outside the root folders.

    The details record resolves the folder again; checking first keeps a
    refused write from leaving a target behind without its details. Imports
    write under a target's path, and root folders are the directories an
    administrator chose for that (ADR-0054), so a caller who may not manage
    them may only name a path inside one.
    """

    if body is None:
        return
    folder = None if body.root_folder is None else host.root_folders.get(body.root_folder)
    if body.path is None or principal.allows("settings.manage"):
        return
    path = PurePosixPath(body.path)
    roots = (folder,) if folder is not None else host.root_folders.list()
    if (
        not path.is_absolute()
        or ".." in path.parts
        or not any(path.is_relative_to(normalize_root_path(root.path)) for root in roots)
    ):
        raise ValueError(f"the path must be inside {'its' if folder else 'a'} root folder")


def _monitor_items(
    host: Runtime, target: LibraryTarget, body: SeriesBody, *, created: bool
) -> None:
    """Record what the body says about each item, on the same rule as details.

    A create records every episode, defaulting to monitored, so a new series
    has an answer for each of its items rather than a silent gap; an update
    only touches the episodes it states.
    """

    for episode in body.episodes:
        if episode.monitored is None and not created:
            continue
        host.details.monitor_item(target, episode.key, monitored=episode.monitored is not False)


def _movie_view(host: Runtime, record: MovieRecord) -> dict[str, object]:
    return movie_payload(record, host.details.get(record.target))


def _series_scene_numbers(record: TvRecord) -> dict[str, object]:
    position = {episode.item.key: index for index, episode in enumerate(record.episodes)}
    entries = sorted(record.scene_numbers or (), key=lambda entry: position[entry.episode])
    return {
        "key": record.target.key,
        "scene_numbers": [
            {
                "episode": entry.episode,
                "season": entry.season,
                "number": entry.number,
                "absolute": entry.absolute,
                "source": entry.source,
                "unverified": entry.unverified,
            }
            for entry in entries
        ],
    }


def _series_aliases(host: Runtime, record: TvRecord) -> dict[str, object]:
    # Only a season-scoped title can lose its season packs to another series, so the whole-library
    # module is read only then, with the naming
    # every host reader passes so it reuses their cached module.
    module = (
        host.library.tv_module("tv", host.naming.values("tv"))
        if any(alias.season is not None for alias in record.aliases)
        else None
    )
    return {
        "key": record.target.key,
        "removed": [
            {"title": alias.title, "season": alias.season, "scene_season": alias.scene_season}
            for alias in record.removed_aliases or ()
        ],
        "aliases": [
            {
                "title": alias.title,
                "season": alias.season,
                "scene_season": alias.scene_season,
                "shared_with": (
                    []
                    if module is None or alias.season is None
                    else [
                        {"key": other.target.key, "title": other.title, "year": other.year}
                        for other in module.sharing_title(record.target, alias.title)
                    ]
                ),
            }
            for alias in record.aliases
        ],
    }


def _series_view(host: Runtime, record: TvRecord) -> dict[str, object]:
    return series_payload(
        record, host.details.get(record.target), host.details.monitored_items(record.target)
    )


def build_router(*, events: EventBus) -> APIRouter:
    router = APIRouter()

    @router.post("/api/v1/movies", response_model=MovieResponse)
    def add_movie(body: MovieBody, host: RuntimeDep, _auth: LibraryManage) -> dict[str, object]:
        record = _movie(body)

        def write() -> None:
            _require_root_folder(host, body.details, _auth)
            host.library.add_movie(record)
            _details(host, record.target, body.details, created=True)

        try:
            host.writes.run(write)
        except (FileExistsError, LookupError, TypeError, ValueError) as error:
            raise problem(error) from None
        events.publish(TargetAdded(record))
        return _movie_view(host, host.library.movie_record(record.target))

    @router.put("/api/v1/movies/{key}", response_model=MovieResponse)
    def update_movie(
        key: str, body: MovieBody, host: RuntimeDep, _auth: LibraryManage
    ) -> dict[str, object]:
        if key != body.key:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "path and body keys differ")
        record = _movie(body)

        def write() -> None:
            _require_root_folder(host, body.details, _auth)
            host.library.replace_movie(record)
            _details(host, record.target, body.details, created=False)

        try:
            host.writes.run(write)
        except (LookupError, TypeError, ValueError) as error:
            raise problem(error) from None
        # Read back: a body that omits a minimum availability keeps the stored one.
        return _movie_view(host, host.library.movie_record(record.target))

    @router.get("/api/v1/movies", response_model=list[MovieResponse], dependencies=[LibraryRead])
    def list_movies(host: RuntimeDep) -> list[dict[str, object]]:
        return [_movie_view(host, record) for record in host.library.movie_records("movie")]

    @router.get("/api/v1/movies/{key}", response_model=MovieResponse, dependencies=[LibraryRead])
    def get_movie(key: str, host: RuntimeDep) -> dict[str, object]:
        try:
            return _movie_view(host, host.library.movie_record(LibraryTarget("movie", key)))
        except LookupError as error:
            raise problem(error) from None

    @router.delete(
        "/api/v1/movies/{key}",
        response_model=TitleRemovedResponse,
        dependencies=[LibraryManage],
    )
    def remove_movie(key: str, host: RuntimeDep) -> dict[str, object]:
        target = LibraryTarget("movie", key)
        try:
            host.removals.remove(target, host.library.remove_movie)
        except LookupError as error:
            raise problem(error) from None
        return {"kind": "movie", "key": key, "removed": True}

    @router.post("/api/v1/series", response_model=SeriesResponse)
    def add_series(body: SeriesBody, host: RuntimeDep, _auth: LibraryManage) -> dict[str, object]:
        record = _series(body)

        def write() -> None:
            _require_root_folder(host, body.details, _auth)
            host.library.add_tv(record)
            _details(host, record.target, body.details, created=True)
            _monitor_items(host, record.target, body, created=True)

        try:
            host.writes.run(write)
        except (FileExistsError, LookupError, TypeError, ValueError) as error:
            raise problem(error) from None
        events.publish(TargetAdded(record))
        return _series_view(host, record)

    @router.put("/api/v1/series/{key}", response_model=SeriesResponse)
    def update_series(
        key: str, body: SeriesBody, host: RuntimeDep, _auth: LibraryManage
    ) -> dict[str, object]:
        if key != body.key:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "path and body keys differ")
        record = _series(body)

        def write() -> None:
            nonlocal record
            _require_root_folder(host, body.details, _auth)
            if "preferred_shape" not in body.model_fields_set:
                # A body that states no numbering keeps the reader's choice; a
                # null one states standard (ADR-0098).
                held = host.library.tv_record(record.target)
                record = replace(record, preferred_shape=held.preferred_shape)
            host.library.replace_tv(record)
            _details(host, record.target, body.details, created=False)
            _monitor_items(host, record.target, body, created=False)

        try:
            host.writes.run(write)
        except (LookupError, TypeError, ValueError) as error:
            raise problem(error) from None
        return _series_view(host, record)

    @router.get("/api/v1/series", response_model=list[SeriesResponse], dependencies=[LibraryRead])
    def list_series(host: RuntimeDep) -> list[dict[str, object]]:
        return [_series_view(host, record) for record in host.library.tv_records("tv")]

    @router.get("/api/v1/series/{key}", response_model=SeriesResponse, dependencies=[LibraryRead])
    def get_series(key: str, host: RuntimeDep) -> dict[str, object]:
        try:
            return _series_view(host, host.library.tv_record(LibraryTarget("tv", key)))
        except LookupError as error:
            raise problem(error) from None

    @router.get(
        "/api/v1/series/{key}/aliases",
        operation_id="readSeriesAliases",
        response_model=SeriesAliasesResponse,
        dependencies=[LibraryRead],
    )
    def read_series_aliases(key: str, host: RuntimeDep) -> dict[str, object]:
        try:
            record = host.library.tv_record(LibraryTarget("tv", key))
        except LookupError as error:
            raise problem(error) from None
        return _series_aliases(host, record)

    @router.put(
        "/api/v1/series/{key}/aliases",
        operation_id="updateSeriesAliases",
        response_model=SeriesAliasesResponse,
        dependencies=[LibraryManage],
    )
    def update_series_aliases(
        key: str, body: SeriesAliasesBody, host: RuntimeDep
    ) -> dict[str, object]:
        """Replace a series' alternative titles, each optionally tied to a season.

        A season-scoped title is how a release naming one season by its own
        title (anime's ``Title Second Arc - 05``) reaches that season. One whose
        releases number that season as another states it as ``scene_season``:
        ``Title Curse S01E05`` is S02E05 with season 2 and scene season 1. A
        title that stands for several seasons is listed once for each, and a
        release is read by the entry with the highest release season at or below
        its own. The TV module validates the list as it validates any series
        write: a blank title, a title repeated without a season or with the same
        release season, one that binds like the series' own
        title, a negative season, or a scene season without the season it stands
        for is refused with nothing stored.
        """

        target = LibraryTarget("tv", key)
        aliases = tuple(
            TitleAlias(alias.title, alias.season, alias.scene_season) for alias in body.aliases
        )

        def write() -> TvRecord:
            record = with_edited_aliases(host.library.tv_record(target), aliases)
            host.library.replace_tv(record)
            return record

        try:
            stored = host.writes.run(write)
        except (LookupError, TypeError, ValueError) as error:
            raise problem(error) from None
        return _series_aliases(host, stored)

    @router.get(
        "/api/v1/series/{key}/scene-numbers",
        operation_id="readSeriesSceneNumbers",
        response_model=SeriesSceneNumbersResponse,
        dependencies=[LibraryRead],
    )
    def read_series_scene_numbers(key: str, host: RuntimeDep) -> dict[str, object]:
        try:
            record = host.library.tv_record(LibraryTarget("tv", key))
        except LookupError as error:
            raise problem(error) from None
        return _series_scene_numbers(record)

    @router.put(
        "/api/v1/series/{key}/scene-numbers",
        operation_id="updateSeriesSceneNumbers",
        response_model=SeriesSceneNumbersResponse,
        dependencies=[LibraryManage],
    )
    def update_series_scene_numbers(
        key: str, body: SeriesSceneNumbersBody, host: RuntimeDep
    ) -> dict[str, object]:
        """Replace how release names number a series' episodes.

        A release or incoming file is matched by an episode's scene numbers
        before its TVDB numbers, as upstream matches a scene source: a scene
        ``S02E01`` entered for TVDB ``S01E14`` makes ``Show.S02E01`` that
        episode. Manual entries stay across metadata refreshes while unchanged
        TheXEM rows remain refreshable (ADR-0080). The TV module validates
        it: an unknown or repeated episode, a season without a number, an
        entry with neither, or a negative number is refused with nothing
        stored.
        """

        target = LibraryTarget("tv", key)

        def write() -> TvRecord:
            current = host.library.tv_record(target)
            held = {entry.episode: entry for entry in current.scene_numbers or ()}
            entries: list[SceneNumber] = []
            for entry in body.scene_numbers:
                existing = held.get(entry.episode)
                keep_thexem = (
                    entry.source == "thexem"
                    and existing is not None
                    and existing.source == "thexem"
                    and existing.season == entry.season
                    and existing.number == entry.number
                    and existing.absolute == entry.absolute
                )
                entries.append(
                    SceneNumber(
                        entry.episode,
                        entry.season,
                        entry.number,
                        entry.absolute,
                        source="thexem" if keep_thexem else "manual",
                        unverified=existing.unverified if keep_thexem and existing else False,
                    )
                )
            record = replace(current, scene_numbers=tuple(entries))
            host.library.replace_tv(record)
            return record

        try:
            stored = host.writes.run(write)
        except (LookupError, TypeError, ValueError) as error:
            raise problem(error) from None
        return _series_scene_numbers(stored)

    @router.delete(
        "/api/v1/series/{key}",
        response_model=TitleRemovedResponse,
        dependencies=[LibraryManage],
    )
    def remove_series(key: str, host: RuntimeDep) -> dict[str, object]:
        target = LibraryTarget("tv", key)
        try:
            host.removals.remove(target, host.library.remove_tv)
        except LookupError as error:
            raise problem(error) from None
        return {"kind": "series", "key": key, "removed": True}

    return router
