"""Native API response and request models for titles."""

from __future__ import annotations

from typing import Literal, TypedDict

from pydantic import BaseModel

from solarr.api.library.models import TargetDetailsResponse


class MovieEditionResponse(TypedDict):
    """One edition of a movie: its item key, the titles naming it, and whether it is the default."""

    key: str
    aliases: list[str]
    is_default: bool


class MovieResponse(TypedDict):
    """A movie record, with where the host keeps it."""

    kind: Literal["movie"]
    key: str
    title: str
    aliases: list[str]
    year: int | None
    tmdb_id: int | None
    imdb_id: str | None
    minimum_availability: str
    details: TargetDetailsResponse | None
    editions: list[MovieEditionResponse]


class SeriesTitleResponse(TypedDict):
    """Another title a series goes by, optionally naming one of its seasons."""

    title: str
    season: int | None
    scene_season: int | None


class SeriesEpisodeResponse(TypedDict):
    """One episode of a series and whether the host wants a file for it.

    ``monitored`` is null for an episode the host holds no flag for.
    """

    key: str
    season: int
    number: int
    air_date: str | None
    absolute_numbers: list[int]
    special_absolute_numbers: list[float]
    daily_part: int
    monitored: bool | None


class SeriesResponse(TypedDict):
    """A series record, with where the host keeps it and its episodes."""

    kind: Literal["series"]
    key: str
    title: str
    aliases: list[SeriesTitleResponse]
    preferred_shape: str | None
    tvdb_id: int | None
    tmdb_id: int | None
    imdb_id: str | None
    details: TargetDetailsResponse | None
    episodes: list[SeriesEpisodeResponse]


class TitleRemovedResponse(BaseModel):
    """A movie or series record this request removed."""

    kind: Literal["movie", "series"]
    key: str
    removed: bool


class SeriesTitleHolderResponse(BaseModel):
    """Another series that binds the same title."""

    key: str
    title: str
    #: Its year, which tells same-titled series apart; null when unknown.
    year: int | None


class SeriesAliasResponse(BaseModel):
    """Another title a series goes by, optionally naming one of its seasons."""

    title: str
    #: The season a release under this title belongs to; null for the whole series.
    season: int | None
    #: The season its releases number ``season`` as; null when they use it as is.
    scene_season: int | None
    #: Other series binding this season-scoped title. While any does, a season
    #: pack named only by the title is claimed by none of them. Always empty for
    #: a title scoped to no season.
    shared_with: list[SeriesTitleHolderResponse]


class RemovedSeriesAliasResponse(BaseModel):
    """A removed title with what it stood for; one entry for each season."""

    title: str
    season: int | None
    scene_season: int | None


class SeriesAliasesResponse(BaseModel):
    key: str
    aliases: list[SeriesAliasResponse]
    #: Titles a person removed in the alias editor, which a refresh does not
    #: add back from the provider. Listing one in ``aliases`` again
    #: restores it. Kept until then: a provider that does not list a
    #: title today may list it after a switch of provider.
    removed: list[RemovedSeriesAliasResponse]


class SceneNumberResponse(BaseModel):
    """How release names number one episode where they differ from TVDB."""

    #: The episode's key.
    episode: str
    #: The scene season and episode number, given together; null when only an
    #: absolute number is.
    season: int | None
    number: int | None
    #: The scene absolute number; null when none is entered.
    absolute: int | None
    #: Where this row came from: ``manual`` (entered by a person) or ``thexem``.
    source: Literal["manual", "thexem"] = "manual"
    #: True when TheXEM extrapolated the number beyond its last mapped episode.
    unverified: bool = False


class SeriesSceneNumbersResponse(BaseModel):
    key: str
    #: The episodes whose release names do not follow TVDB, in episode order.
    scene_numbers: list[SceneNumberResponse]
