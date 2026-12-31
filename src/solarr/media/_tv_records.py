"""TV records, monitoring choices, title scopes, and state indexing."""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from enum import StrEnum
from typing import Literal

from solarr_parser import Episodes, InterpretationShape, normalize_title
from solarr_plugin_api import EpisodeMetadata

from .claims import LibraryTarget, MediaItem
from .presentation import ItemGroup

#: What a reader calls one of these targets. A presentation word, not identity.
PRESENTATION_KIND = "series"
#: What a media server calls one, as cleanup matches it.
EXTERNAL_KIND = "series"
#: How this module divides a series for a reader. A presentation word too.
GROUP_KIND = "season"
#: The division season zero states instead: material outside the run order.
SPECIALS_GROUP_KIND = "specials"
#: Season zero is the ecosystem's spelling of "not part of the numbered run".
SPECIALS_SEASON = 0

#: Where an episode's scene numbering came from (ADR-0080).
SceneNumberSource = Literal["manual", "thexem"]
SCENE_SOURCES: frozenset[str] = frozenset({"manual", "thexem"})

#: How far back ``RECENT`` reaches, as ``EpisodeMonitoredService`` does.
_RECENT = timedelta(days=90)
# Release names spell Great Britain the way TVDB titles and scene names do.
_SCENE_COUNTRY = {"GB": "UK"}
_WORD_RE = re.compile(r"[^\W_]+")


def season_group(season: int) -> ItemGroup:
    """The section one episode's season is, as a reader would head it."""

    if season == SPECIALS_SEASON:
        return ItemGroup("specials", SPECIALS_GROUP_KIND, None, "Specials", season)
    return ItemGroup(f"season-{season}", GROUP_KIND, season, f"Season {season}", season)


class EpisodeChoice(StrEnum):
    """Which episodes of a series being added to monitor.

    Only choices that mean something before any file exists; none of them
    includes the specials.
    """

    ALL = "all"
    FUTURE = "future"
    RECENT = "recent"
    FIRST_SEASON = "first_season"
    LATEST_SEASON = "latest_season"
    PILOT = "pilot"


def chosen_episode(
    choice: EpisodeChoice,
    season: int,
    number: int,
    air_date: date | None,
    *,
    seasons: Collection[int],
    today: date,
) -> bool:
    """Whether ``choice`` monitors one episode of a series with these seasons.

    An episode dated today may not have aired yet, so it still counts as future.
    """

    if season <= 0:
        return False
    match choice:
        case EpisodeChoice.ALL:
            return True
        case EpisodeChoice.FUTURE:
            return air_date is None or air_date >= today
        case EpisodeChoice.RECENT:
            return air_date is None or air_date >= today - _RECENT
        case EpisodeChoice.LATEST_SEASON:
            return season == max(seasons)
        case EpisodeChoice.FIRST_SEASON:
            return season == min(value for value in seasons if value > 0)
        case EpisodeChoice.PILOT:
            return number == 1 and season == min(value for value in seasons if value > 0)


@dataclass(frozen=True, slots=True)
class TitleAlias:
    """Another title of a series, for the whole series or for one TVDB season.

    ``scene_season`` is the season releases under this title number ``season``
    as, where they count from another (upstream's ``SceneSeasonNumber``):
    ``Title Curse S01E05`` is S02E05 with ``season`` 2 and ``scene_season`` 1.
    None means they use the TVDB season.
    """

    title: str
    season: int | None = None
    scene_season: int | None = None


@dataclass(frozen=True, slots=True)
class TitleScope:
    """The season a bound title names, and what its releases number that as."""

    season: int | None = None
    scene_season: int | None = None

    @property
    def first(self) -> int | None:
        """The lowest season a release may state under it; None for any."""

        return self.season if self.scene_season is None else self.scene_season


#: Every scope one title has; more than one only when each names a season.
TitleScopes = tuple[TitleScope, ...]
WHOLE_SERIES = TitleScope()


def stated_scope(episodes: Episodes, scopes: TitleScopes) -> TitleScope | None:
    """Which of its title's scopes a release is read under, or None for none."""

    if len(scopes) == 1:
        return scopes[0]
    if not episodes.seasons:
        named = {scope.season for scope in scopes}
        return TitleScope(named.pop()) if len(named) == 1 else WHOLE_SERIES
    if len(episodes.seasons) != 1:
        return None
    stated = episodes.seasons[0]
    reached = [
        (scope.first, scope)
        for scope in scopes
        if scope.first is not None and scope.first <= stated
    ]
    return max(reached, key=lambda entry: entry[0])[1] if reached else None


def in_scope(episodes: Episodes, scopes: TitleScopes) -> tuple[Episodes, int | None] | None:
    """The numbering in TVDB seasons and the season it is held to, or None."""

    scope = stated_scope(episodes, scopes)
    if scope is None:
        return None
    if scope.season is None or scope.scene_season is None or not episodes.seasons:
        return episodes, scope.season
    if len(episodes.seasons) != 1 or episodes.seasons[0] < scope.scene_season:
        return None
    season = scope.season + episodes.seasons[0] - scope.scene_season
    return replace(episodes, seasons=(season,)), season


@dataclass(frozen=True, slots=True)
class SceneNumber:
    """How release names number one episode where they differ from TVDB."""

    #: The episode's item key.
    episode: str
    season: int | None = None
    number: int | None = None
    absolute: int | None = None
    source: SceneNumberSource = "manual"
    unverified: bool = False


@dataclass(frozen=True, slots=True)
class EpisodeRecord:
    item: MediaItem
    season: int
    number: int
    absolute_numbers: tuple[int, ...] = ()
    special_absolute_numbers: tuple[float, ...] = ()
    air_date: date | None = None
    daily_part: int = 0
    #: The metadata title; empty when unknown (naming renders it).
    title: str = ""


@dataclass(frozen=True, slots=True)
class TvRecord:
    target: LibraryTarget
    title: str
    aliases: tuple[TitleAlias, ...]
    episodes: tuple[EpisodeRecord, ...]
    preferred_shape: InterpretationShape | None = None
    tvdb_id: int | None = None
    tmdb_id: int | None = None
    imdb_id: str | None = None
    #: The provider's ISO 3166-1 alpha-2 origin country; empty when unknown.
    original_country: str = ""
    #: The metadata year, or None when unknown (year naming tokens).
    year: int | None = None
    removed_aliases: tuple[TitleAlias, ...] | None = None
    scene_numbers: tuple[SceneNumber, ...] | None = None


def with_edited_aliases(record: TvRecord, aliases: tuple[TitleAlias, ...]) -> TvRecord:
    """The record with a person's alias list, remembering the titles they removed."""

    stated = {normalize_title(alias.title) for alias in aliases}
    removed: dict[str, tuple[TitleAlias, ...]] = {}
    for held in (record.removed_aliases or (), record.aliases):
        entries: dict[str, list[TitleAlias]] = {}
        for alias in held:
            key = normalize_title(alias.title)
            if key and key not in stated:
                found = entries.setdefault(key, [])
                found.append(replace(alias, title=found[0].title) if found else alias)
        removed.update({key: tuple(found) for key, found in entries.items()})
    return replace(
        record,
        aliases=aliases,
        removed_aliases=tuple(alias for found in removed.values() for alias in found),
    )


def with_episodes(record: TvRecord, episodes: tuple[EpisodeRecord, ...]) -> TvRecord:
    """The record with ``episodes``, keeping the scene numbers of those it still has."""

    scene = record.scene_numbers
    if scene is not None:
        kept = {episode.item.key for episode in episodes}
        scene = tuple(entry for entry in scene if entry.episode in kept)
    return replace(record, episodes=episodes, scene_numbers=scene)


def record_identifiers(record: TvRecord) -> dict[str, str]:
    identifiers: dict[str, str] = {}
    if record.tvdb_id is not None:
        identifiers["tvdb"] = str(record.tvdb_id)
    if record.tmdb_id is not None:
        identifiers["tmdb"] = str(record.tmdb_id)
    if record.imdb_id is not None:
        identifiers["imdb"] = record.imdb_id
    return identifiers


@dataclass(frozen=True, slots=True)
class SceneIndex:
    """Upstream's scene lookups over the entered numbers, each in episode order."""

    standard: dict[tuple[int, int], tuple[MediaItem, ...]]
    absolute: dict[int, tuple[MediaItem, ...]]
    seasons: dict[int, tuple[MediaItem, ...]]


NO_SCENE = SceneIndex({}, {}, {})


@dataclass(frozen=True, slots=True)
class TvState:
    record: TvRecord
    standard: dict[tuple[int, int], MediaItem]
    absolute: dict[tuple[int | None, int], MediaItem]
    special_absolute: dict[tuple[int | None, float], MediaItem]
    dated: dict[tuple[date, int], MediaItem]
    episodes_by_item: dict[MediaItem, EpisodeRecord]
    scene: SceneIndex = NO_SCENE


@dataclass(frozen=True, slots=True)
class TitleFacts:
    bindings: dict[str, TitleScopes]
    #: Country-qualified titles derived from the record, bound like aliases.
    country_aliases: tuple[str, ...]


def _country_aliases(record: TvRecord) -> tuple[str, ...]:
    country = record.original_country
    if not country:
        return ()
    spelling = _SCENE_COUNTRY.get(country, country)
    words: list[str] = _WORD_RE.findall(record.title)
    if words and words[-1].upper() in {country, spelling}:
        return ()
    return (f"{record.title} ({spelling})",)


def title_facts(record: TvRecord, held_titles: set[str]) -> TitleFacts:
    canonical_binding = normalize_title(record.title)
    if not canonical_binding:
        raise ValueError("TV title binding must be non-blank")
    bindings: dict[str, TitleScopes] = {canonical_binding: (WHOLE_SERIES,)}
    for alias in record.aliases:
        key = normalize_title(alias.title)
        if not key:
            raise ValueError("TV alias must be non-blank")
        scope = TitleScope(alias.season, alias.scene_season)
        held = bindings.get(key, ())
        if any(scope.first is None or other.first in (None, scope.first) for other in held):
            raise ValueError(
                f"ambiguous title binding: {alias.title!r} is listed twice; a repeated title "
                "needs a season on each, and a different release season"
            )
        bindings[key] = (*held, scope)
    # Derived, so a held alias or title already spelling it wins quietly.
    country_aliases: list[str] = []
    for title in _country_aliases(record):
        key = normalize_title(title)
        if key and key not in bindings and key not in held_titles:
            bindings[key] = (WHOLE_SERIES,)
            country_aliases.append(title)
    return TitleFacts(bindings, tuple(country_aliases))


def _insert_unique[LocatorT](
    index: dict[LocatorT, MediaItem], key: LocatorT, item: MediaItem
) -> None:
    if key in index:
        raise ValueError(f"ambiguous episode locator: {key!r}")
    index[key] = item


def build_scene_index(record: TvRecord) -> SceneIndex:
    entries = record.scene_numbers or ()
    if not entries:
        return NO_SCENE
    order = {episode.item.key: position for position, episode in enumerate(record.episodes)}
    items = {episode.item.key: episode.item for episode in record.episodes}
    standard: dict[tuple[int, int], list[str]] = {}
    absolute: dict[int, list[str]] = {}
    seasons: dict[int, list[str]] = {}
    seen: set[str] = set()
    for entry in entries:
        if entry.episode not in items:
            raise ValueError(f"scene number names no episode of the series: {entry.episode!r}")
        if entry.episode in seen:
            raise ValueError(f"two scene numbers for one episode: {entry.episode!r}")
        seen.add(entry.episode)
        if (entry.season is None) != (entry.number is None):
            raise ValueError("a scene season and episode number are given together")
        if entry.season is None and entry.absolute is None:
            raise ValueError("a scene number gives a season and episode or an absolute number")
        if any(
            value is not None and value < 0
            for value in (entry.season, entry.number, entry.absolute)
        ):
            raise ValueError("scene numbers must not use negative sentinels")
        if entry.source not in SCENE_SOURCES:
            raise ValueError(f"unknown scene number source: {entry.source!r}")
        if entry.unverified and entry.source != "thexem":
            raise ValueError("only TheXEM scene numbers may be unverified")
        if entry.season is not None and entry.number is not None:
            standard.setdefault((entry.season, entry.number), []).append(entry.episode)
            seasons.setdefault(entry.season, []).append(entry.episode)
        if entry.absolute is not None:
            absolute.setdefault(entry.absolute, []).append(entry.episode)
    # TheXEM maps every episode of a series it remaps, so upstream's scene
    # season lookup finds them all. A person enters only the episodes that
    # differ: any other keeps its TVDB pair as its scene number, unless an
    # entered episode holds that pair.
    paired = {key for keys in standard.values() for key in keys}
    for episode in record.episodes if standard else ():
        if episode.item.key not in paired and (episode.season, episode.number) not in standard:
            seasons.setdefault(episode.season, []).append(episode.item.key)

    def ordered(keys: list[str]) -> tuple[MediaItem, ...]:
        return tuple(items[key] for key in sorted(keys, key=order.__getitem__))

    return SceneIndex(
        {locator: ordered(keys) for locator, keys in standard.items()},
        {number: ordered(keys) for number, keys in absolute.items()},
        {season: ordered(keys) for season, keys in seasons.items()},
    )


def build_state(owner: str, record: TvRecord, existing_keys: Collection[str]) -> TvState:
    if record.target.owner != owner:
        raise ValueError("TV record target belongs to another module")
    if record.target.key in existing_keys:
        raise ValueError(f"duplicate target key: {record.target.key!r}")
    if not record.title.strip():
        raise ValueError("TV title must be non-blank")
    if not record.episodes:
        raise ValueError("TV target must expand to at least one item")

    for alias in record.aliases:
        if alias.season is not None and alias.season < 0:
            raise ValueError("TV alias season must not use a negative sentinel")
        if alias.scene_season is not None:
            if alias.scene_season < 0:
                raise ValueError("TV alias scene season must not use a negative sentinel")
            if alias.season is None:
                raise ValueError("a TV alias scene season needs the season it stands for")

    standard: dict[tuple[int, int], MediaItem] = {}
    absolute: dict[tuple[int | None, int], MediaItem] = {}
    special_absolute: dict[tuple[int | None, float], MediaItem] = {}
    absolute_candidates: dict[int, list[MediaItem]] = {}
    special_candidates: dict[float, list[MediaItem]] = {}
    dated: dict[tuple[date, int], MediaItem] = {}
    dated_candidates: dict[tuple[date, int], list[MediaItem]] = {}
    episode_by_item: dict[MediaItem, EpisodeRecord] = {}
    item_keys: set[str] = set()
    for episode in record.episodes:
        if episode.item.target != record.target:
            raise ValueError("episode item belongs to another target")
        if episode.item.key in item_keys:
            raise ValueError("duplicate episode item key")
        if episode.season < 0 or episode.number < 0 or episode.daily_part < 0:
            raise ValueError("episode locators must not use negative sentinels")
        item_keys.add(episode.item.key)
        episode_by_item[episode.item] = episode
        _insert_unique(standard, (episode.season, episode.number), episode.item)
        for number in episode.absolute_numbers:
            if number < 0:
                raise ValueError("absolute locators must not use negative sentinels")
            _insert_unique(absolute, (episode.season, number), episode.item)
            absolute_candidates.setdefault(number, []).append(episode.item)
        for number in episode.special_absolute_numbers:
            if number < 0:
                raise ValueError("absolute locators must not use negative sentinels")
            _insert_unique(special_absolute, (episode.season, number), episode.item)
            special_candidates.setdefault(number, []).append(episode.item)
        if episode.air_date is not None:
            key = (episode.air_date, episode.daily_part)
            dated_candidates.setdefault(key, []).append(episode.item)

    # A shared air date costs the dated lookup, not the record: index only
    # the dates exactly one episode holds and leave the rest unresolvable.
    for locator, items in dated_candidates.items():
        if len(items) == 1:
            dated[locator] = items[0]
    for number, items in absolute_candidates.items():
        if len(items) == 1:
            absolute[(None, number)] = items[0]
    for number, items in special_candidates.items():
        if len(items) == 1:
            special_absolute[(None, number)] = items[0]

    return TvState(
        record,
        standard,
        absolute,
        special_absolute,
        dated,
        episode_by_item,
        build_scene_index(record),
    )


def episodes_by_number(
    listed: Iterable[EpisodeMetadata],
) -> Mapping[tuple[int, int], EpisodeMetadata]:
    """A provider's episodes by season and number; the first listing of one wins."""

    found: dict[tuple[int, int], EpisodeMetadata] = {}
    for episode in listed:
        found.setdefault((episode.season, episode.number), episode)
    return found
