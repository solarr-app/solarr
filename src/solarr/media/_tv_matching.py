"""Pure TV episode resolution, claim refusals, and indexer search queries."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace
from datetime import date, timedelta

from solarr_parser import Episodes, InterpretationShape, ParsedRelease, normalize_title, tv_parser
from solarr_plugin_api import SEARCH_KIND_ANIME, SEARCH_KIND_TV, IndexerQuery, MetadataIdentifier

from ._matching import BindingIndex, release_title_keys
from ._search_text import clean_search_title, respelled
from ._tv_records import (
    SPECIALS_SEASON,
    WHOLE_SERIES,
    EpisodeRecord,
    SceneNumber,
    TitleScope,
    TvRecord,
    TvState,
    record_identifiers,
)
from .claims import MediaClaim, MediaItem
from .presentation import unreleased
from .reader import ReleaseReading, video_detail

# Bounds indexer fan-out: each title is one request per indexer (ADR-0054).
_MAX_SEARCH_TITLES = 8
# Alternate-title queries stop once a search holds this many queries per
# indexer; every scope's canonical-title query is always sent. A second
# spelling of each may follow.
_MAX_SEARCH_QUERIES = 16
# How far ahead of today a release's air date may be before it is read as a
# misparse: the limit newer upstream (4cfd439cb) chose, wider than the emulated
# version's one day.
EARLY_RELEASE_LIMIT = timedelta(days=14)

# With no declared preference, the season-episode reading wins — upstream's
# standard-series behavior. Absolute readings win only by declared preference.
DEFAULT_SHAPE_ORDER: dict[InterpretationShape, int] = {
    InterpretationShape.SEASON_EPISODE: 0,
    InterpretationShape.DATED_EPISODE: 1,
    InterpretationShape.ABSOLUTE_EPISODE: 2,
    InterpretationShape.UNNUMBERED: 3,
}

# A season named in a folder in the spellings a pack uses, beside what the
# parser reads: ``2nd Season``, ``Staffel 2``, ``Season 2 Part 1``.
_FOLDER_SEASON_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:season|staffel|saison|stagione|temporada|sezon|s)[\s._-]*(\d{1,2})"
    r"(?![0-9])|(?<![A-Za-z0-9])(\d{1,2})(?:st|nd|rd|th)[\s._-]+season(?![A-Za-z0-9])",
    re.IGNORECASE,
)


def folder_seasons(folder: str) -> frozenset[int]:
    """Every season a folder name states, by the parser or by the season word."""

    stated = tv_parser.parse(folder)
    seasons = set(stated.episodes.seasons) if stated else set()
    seasons.update(int(first or second) for first, second in _FOLDER_SEASON_RE.findall(folder))
    return frozenset(seasons)


def is_pack(release: ParsedRelease) -> bool:
    """Whether a reading states whole seasons rather than numbered episodes."""

    episodes = release.episodes
    return (
        episodes is not None
        and episodes.is_full_season
        and (bool(episodes.seasons) or episodes.is_season_title)
        and not episodes.numbers
        and not episodes.absolute_numbers
    )


def stated_shape(release: ParsedRelease) -> InterpretationShape:
    """The structural shape one interpretation states (ADR-0011 predicates)."""

    episodes = release.episodes
    if episodes is None:
        return InterpretationShape.UNNUMBERED
    if episodes.air_date is not None:
        return InterpretationShape.DATED_EPISODE
    if episodes.absolute_numbers or episodes.special_absolute_numbers:
        return InterpretationShape.ABSOLUTE_EPISODE
    return InterpretationShape.SEASON_EPISODE


def within_season_scope(
    state: TvState, items: tuple[MediaItem, ...], season_scope: int | None
) -> bool:
    if season_scope is None:
        return True
    return all(state.episodes_by_item[item].season == season_scope for item in items)


def _lookup_all[LocatorT](
    index: dict[LocatorT, MediaItem], keys: tuple[LocatorT, ...]
) -> tuple[MediaItem, ...] | None:
    items: list[MediaItem] = []
    for key in keys:
        item = index.get(key)
        if item is None:
            return None
        items.append(item)
    return tuple(items)


def _standard_items(
    state: TvState, season: int, numbers: tuple[int, ...], season_scope: int | None
) -> tuple[MediaItem, ...] | None:
    """Upstream's ``GetStandardEpisodes`` for a scene source."""

    items: list[MediaItem] = []
    for number in numbers:
        scene = state.scene.standard.get((season, number), ())
        if scene and within_season_scope(state, scene, season_scope):
            items.extend(scene)
            continue
        item = state.standard.get((season, number))
        if item is None:
            return None
        items.append(item)
    return tuple(items)


def _season_items(
    state: TvState, seasons: set[int], *, scene: bool, season_scope: int | None
) -> tuple[MediaItem, ...] | None:
    """Every episode of each season, or None when one has none."""

    items: list[MediaItem] = []
    for season in sorted(seasons):
        found = state.scene.seasons.get(season, ()) if scene else ()
        if not found or not within_season_scope(state, found, season_scope):
            found = tuple(
                episode.item for episode in state.record.episodes if episode.season == season
            )
        if not found:
            return None
        items.extend(found)
    return tuple(items)


def _absolute_items(
    state: TvState, episodes: Episodes, season_scope: int | None
) -> tuple[MediaItem, ...] | None:
    """Upstream's ``GetAnimeEpisodes`` order for absolute numbers."""

    season = season_scope
    if season is None and len(episodes.seasons) == 1 and not episodes.numbers:
        season = episodes.seasons[0] if episodes.seasons[0] > 1 else None
    items: list[MediaItem] = []
    for number in episodes.absolute_numbers:
        found: tuple[MediaItem, ...] = ()
        if season is not None:
            found = state.scene.standard.get((season, number), ())
            if not within_season_scope(state, found, season_scope):
                found = ()
            if not found and (item := state.standard.get((season, number))) is not None:
                found = (item,)
        else:
            found = state.scene.absolute.get(number, ())
            if len(found) > 1:
                found = ()
        if not found:
            item = state.absolute.get((season_scope, number))
            if item is None:
                return None
            found = (item,)
        items.extend(found)
    return tuple(items)


def resolve_items(
    state: TvState,
    bindings: BindingIndex,
    interpretation: ParsedRelease,
    episodes: Episodes,
    season_scope: int | None,
) -> tuple[MediaItem, ...] | None:
    """The items ``episodes`` names: the interpretation's, in TVDB seasons."""

    resolved: list[tuple[MediaItem, ...]] = []

    if episodes.numbers:
        if len(episodes.seasons) != 1:
            return None
        standard = _standard_items(state, episodes.seasons[0], episodes.numbers, season_scope)
        if standard is None:
            return None
        resolved.append(standard)
    elif episodes.is_full_season and (episodes.seasons or episodes.is_season_title):
        if episodes.is_season_title:
            if season_scope is None or bindings.shared(release_title_keys(interpretation)):
                return None
            # An alias season is a TVDB season (ADR-0075), not a scene one.
            season_items = _season_items(
                state, {season_scope}, scene=False, season_scope=season_scope
            )
        else:
            season_items = _season_items(
                state, set(episodes.seasons), scene=True, season_scope=season_scope
            )
        if season_items is None:
            return None
        resolved.append(season_items)

    if episodes.absolute_numbers:
        absolute = _absolute_items(state, episodes, season_scope)
        if absolute is None:
            return None
        resolved.append(absolute)
    if episodes.special_absolute_numbers:
        specials = _lookup_all(
            state.special_absolute,
            tuple((season_scope, number) for number in episodes.special_absolute_numbers),
        )
        if specials is None:
            return None
        resolved.append(specials)
    if episodes.air_date is not None:
        dated = state.dated.get((episodes.air_date, episodes.daily_part))
        if dated is None:
            return None
        resolved.append((dated,))

    if not resolved:
        return None
    canonical_sets = {frozenset(items) for items in resolved}
    if len(canonical_sets) != 1:
        return None
    wanted = canonical_sets.pop()
    return tuple(episode.item for episode in state.record.episodes if episode.item in wanted)


def _search_locator(
    episode: EpisodeRecord, scene: SceneNumber | None, scope: TitleScope = WHOLE_SERIES
) -> tuple[int, int]:
    """The season and number an indexer is asked for: the scene pair if entered."""

    paired = scene is not None and scene.season is not None and scene.number is not None
    if scope.scene_season is not None:
        number = scene.number if paired and scene.season == scope.season else episode.number
        return scope.scene_season, number
    if paired:
        return scene.season, scene.number
    return episode.season, episode.number


def _search_scopes(
    located: Iterable[tuple[int, int]], *, specials: bool
) -> list[tuple[int, int | None]]:
    """One scope per season, or per episode for a lone one and every special."""

    pairs = tuple(located)
    scopes: list[tuple[int, int | None]] = []
    for season in sorted({season for season, _ in pairs}):
        numbers = list(dict.fromkeys(number for at, number in pairs if at == season))
        if not specials and season != SPECIALS_SEASON and len(numbers) > 1:
            scopes.append((season, None))
        else:
            scopes.extend((season, number) for number in numbers)
    return scopes


def build_search_queries(
    record: TvRecord,
    episodes: tuple[EpisodeRecord, ...],
    feed_categories: tuple[int, ...],
) -> tuple[IndexerQuery, ...]:
    """Upstream's season and episode searches, each under every title.

    Titles worth a second spelling follow in the same order, so they take
    nothing from the searches above them.
    """

    seasons = {episode.season for episode in episodes}
    titles = [(record.title, WHOLE_SERIES)]
    spellings = {normalize_title(record.title)}
    listed = Counter(normalize_title(alias.title) for alias in record.aliases)
    for alias in record.aliases:
        if alias.season is not None and seasons != {alias.season}:
            continue
        normalized = normalize_title(alias.title)
        if not normalized or (normalized not in spellings and len(spellings) == _MAX_SEARCH_TITLES):
            continue
        scope = TitleScope(alias.season, alias.scene_season)
        if listed[normalized] > 1:
            scope = replace(scope, scene_season=scope.first)
        titles.append((alias.title, scope))
        spellings.add(normalized)
    scene = {entry.episode: entry for entry in record.scene_numbers or ()}

    def scopes(title: TitleScope) -> list[tuple[int, int | None]]:
        return _search_scopes(
            (_search_locator(episode, scene.get(episode.item.key), title) for episode in episodes),
            specials=title.season == SPECIALS_SEASON,
        )

    identifiers = tuple(
        MetadataIdentifier(namespace, value)
        for namespace, value in record_identifiers(record).items()
    )
    kind = (
        SEARCH_KIND_ANIME
        if record.preferred_shape is InterpretationShape.ABSOLUTE_EPISODE
        else SEARCH_KIND_TV
    )
    queries = [
        IndexerQuery(
            _scoped_text(title, season, number),
            feed_categories,
            title=title,
            search_title=clean_search_title(title),
            season=season,
            episode=number,
            identifiers=() if index else identifiers,
            kind=kind,
        )
        for index, (title, scope) in enumerate(titles)
        for season, number in scopes(scope)
    ]
    del queries[max(len(scopes(WHOLE_SERIES)), _MAX_SEARCH_QUERIES) :]
    asked = {query.query.casefold() for query in queries}
    for query in tuple(queries):
        spelling = respelled(query.title)
        if spelling and query.season is not None:
            text = _scoped_text(spelling, query.season, query.episode)
            if text.casefold() not in asked:
                asked.add(text.casefold())
                queries.append(replace(query, query=text, respelled=True))
    return tuple(queries)


def _scoped_text(title: str, season: int, number: int | None) -> str:
    return f"{title} S{season:02d}" + ("" if number is None else f"E{number:02d}")


def check_claim_refusal(
    state: TvState, claim: MediaClaim, requested: frozenset[MediaItem], today: date
) -> str | None:
    """Upstream's ``MultiSeasonSpecification``, ``SingleEpisodeSearchMatchSpecification``,
    and ``FullSeasonSpecification`` for a season pack."""

    dated = claim.interpretation.episodes
    if (
        dated is not None
        and dated.air_date is not None
        and dated.air_date > today + EARLY_RELEASE_LIMIT
    ):
        return (
            f"dated {dated.air_date.isoformat()}, more than "
            f"{EARLY_RELEASE_LIMIT.days} days ahead: read as a misparsed name"
        )
    claim_seasons = {state.episodes_by_item[item].season for item in claim.items}
    if len(claim_seasons) > 1:
        return (
            "a pack of several seasons is not grabbed automatically; "
            "grab it from a manual search to import every season"
        )
    if not is_pack(claim.interpretation):
        return None
    if len(requested) == 1 and frozenset(claim.items) != requested:
        return "a full season pack, not the requested episode"
    has_dates = any(episode.air_date is not None for episode in state.record.episodes)
    if any(
        unreleased(state.episodes_by_item[item].air_date, has_dates, today) for item in claim.items
    ):
        return "the full season pack includes episodes that have not aired yet"
    return None


def check_import_refusal(
    state: TvState, requested: frozenset[MediaItem], own: MediaClaim | None, folder: str
) -> str | None:
    """Upstream's ``FullSeasonSpecification`` and ``MultiSeasonPackSpecification``."""

    episodes = None if own is None else own.interpretation.episodes
    if episodes is not None and episodes.is_full_season:
        return (
            "single episode file contains all episodes in seasons; "
            "review the file name or import it manually"
        )
    episodes_by_item = state.episodes_by_item
    if len({episodes_by_item[item].season for item in requested}) < 2:
        return None
    absolute_only = (
        episodes is not None and bool(episodes.absolute_numbers) and not episodes.numbers
    )
    if (
        own is None
        or episodes is None
        or (
            episodes.air_date is None
            and (
                state.record.preferred_shape is not InterpretationShape.ABSOLUTE_EPISODE
                if absolute_only
                else not episodes.seasons or episodes.is_mini_series
            )
        )
    ):
        return (
            "unable to determine the season of a file in a pack of several seasons; "
            "review the file name or import it manually"
        )
    if absolute_only:
        seasons = folder_seasons(folder)
        if seasons and (
            len(seasons) != 1
            or any(episodes_by_item[item].season not in seasons for item in own.items)
        ):
            named = ", ".join(str(season) for season in sorted(seasons))
            return (
                f"the file is in a folder naming season {named}, but its absolute "
                "episode number maps to a different season; import it manually"
            )
    return None


def check_restates_grab(own: MediaClaim, grabbed: ReleaseReading) -> bool:
    """``Show S02E11`` holding ``Show 2nd Season - 11`` (ADR-0061)."""

    parsed = video_detail(grabbed)
    if parsed is None:
        return False
    file = own.interpretation.episodes
    release = parsed.episodes
    return (
        file is not None
        and release is not None
        and not file.numbers
        and bool(release.numbers)
        and set(file.absolute_numbers) == set(release.numbers)
        and len(release.seasons) == 1
        and folder_seasons(own.interpretation.title) == set(release.seasons)
    )
