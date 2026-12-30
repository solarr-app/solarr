"""Pure in-memory TV target and episode claim module."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Literal, TypeVar

from solarr_parser import (
    Episodes,
    InterpretationShape,
    ParsedRelease,
    TitleContext,
    normalize_title,
    parse,
)
from solarr_plugin_api import (
    SEARCH_KIND_ANIME,
    SEARCH_KIND_TV,
    IndexerQuery,
    MetadataIdentifier,
    MetadataResult,
)

from ._matching import (
    BindingIndex,
    interpretation_scope,
    release_title_keys,
    script_keys,
    view_names_target,
)
from ._naming import (
    CLEANING_FIELDS,
    FILE_TOKENS,
    SAMPLE_MEDIA,
    Cleaning,
    FileFacts,
    NamingExample,
    NamingField,
    TokenRule,
    Value,
    check_fields,
    clean_title,
    clean_title_the,
    clean_value,
    cleaning_of,
    file_values,
    media_values,
    metadata_identifiers,
    number_value,
    quality_values,
    render_segment,
    render_template,
    resolve_values,
    text_value,
    title_first_character,
    title_the,
    title_year,
)
from .claims import (
    LibraryTarget,
    MediaClaim,
    MediaItem,
    MonitoringChange,
    TargetEvaluation,
    WantedExclusions,
)
from .cleanup import CleanupDescriptor, CleanupItem
from .content import VideoContentClassifier
from .presentation import (
    ItemGroup,
    ItemPresentation,
    TargetFacts,
    TargetPresentation,
    sort_key,
    unreleased,
)
from .reader import DEFAULT_VIDEO_READER, ReleaseReader, ReleaseReading, video_detail

LocatorT = TypeVar("LocatorT")

#: What a reader calls one of these targets. A presentation word, not identity.
PRESENTATION_KIND = "series"
#: What a media server calls one, as cleanup matches it.
EXTERNAL_KIND = "series"

#: How this module divides a series for a reader. A presentation word too.
GROUP_KIND = "season"

#: The division season zero states instead: material outside the run order.
SPECIALS_GROUP_KIND = "specials"

#: Season zero is the ecosystem's spelling of "not part of the numbered run",
#: and every source this module is fed from — TheTVDB, the compatibility
#: importers, upstream's own database — files specials under it. It is a
#: numbering convention rather than a season a reader would name that way, so
#: the group it produces says ``specials`` and carries no number.
SPECIALS_SEASON = 0


def _season_group(season: int) -> ItemGroup:
    """The section one episode's season is, as a reader would head it.

    Ordered by the season number, specials included, so the sections read in
    the same order as the episodes inside them: this module already orders its
    items by ``(season, number)``, and a heading order that disagreed with the
    item order would put a reader's second section above its first.
    """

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


#: How far back ``RECENT`` reaches, as ``EpisodeMonitoredService`` does.
_RECENT = timedelta(days=90)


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
    as, where they count from another (upstream's ``SceneSeasonNumber``): ``Title Curse S01E05`` is
    S02E05 with ``season`` 2 and
    ``scene_season`` 1. None means they use the TVDB season.

    One title may stand for several seasons, as one entry each; they
    differ in the season releases state.
    """

    title: str
    season: int | None = None
    scene_season: int | None = None


@dataclass(frozen=True, slots=True)
class _TitleScope:
    """The season a bound title names, and what its releases number that as."""

    season: int | None = None
    scene_season: int | None = None

    @property
    def first(self) -> int | None:
        """The lowest season a release may state under it; None for any."""

        return self.season if self.scene_season is None else self.scene_season


#: Every scope one title has; more than one only when each names a season.
_TitleScopes = tuple[_TitleScope, ...]
_WHOLE_SERIES = _TitleScope()


def _stated_scope(episodes: Episodes, scopes: _TitleScopes) -> _TitleScope | None:
    """Which of its title's scopes a release is read under, or None for none.

    Of several, the one counting from the highest season at or below the stated
    one. A name that states no season does not say which of several
    TVDB seasons it means, so its title then names none.
    """

    if len(scopes) == 1:
        return scopes[0]
    if not episodes.seasons:
        named = {scope.season for scope in scopes}
        return _TitleScope(named.pop()) if len(named) == 1 else _WHOLE_SERIES
    if len(episodes.seasons) != 1:
        return None
    stated = episodes.seasons[0]
    reached = [
        (scope.first, scope)
        for scope in scopes
        if scope.first is not None and scope.first <= stated
    ]
    return max(reached, key=lambda entry: entry[0])[1] if reached else None


def _in_scope(episodes: Episodes, scopes: _TitleScopes) -> tuple[Episodes, int | None] | None:
    """The numbering in TVDB seasons and the season it is held to, or None.

    As upstream's ``ParsingService.Map``: a title numbered from scene season C
    for TVDB season S reads a stated season R as S + R - C, and one below C is
    not this title's. A name that states no season is S itself.
    """

    scope = _stated_scope(episodes, scopes)
    if scope is None:
        return None
    if scope.season is None or scope.scene_season is None or not episodes.seasons:
        return episodes, scope.season
    if len(episodes.seasons) != 1 or episodes.seasons[0] < scope.scene_season:
        return None
    season = scope.season + episodes.seasons[0] - scope.scene_season
    return replace(episodes, seasons=(season,)), season


#: Where an episode's scene numbering came from (ADR-0080).
SceneNumberSource = Literal["manual", "thexem"]
_SCENE_SOURCES: frozenset[str] = frozenset({"manual", "thexem"})


@dataclass(frozen=True, slots=True)
class SceneNumber:
    """How release names number one episode where they differ from TVDB.

    Upstream's ``SceneSeasonNumber``/``SceneEpisodeNumber`` and
    ``SceneAbsoluteEpisodeNumber``: ``season`` and ``number`` come together,
    and either the pair or ``absolute`` is given. Several episodes may share a
    scene number (one scene release covering two TVDB episodes), and a release
    named by it is all of them. ``source`` records whether a person entered the
    row or TheXEM supplied it (ADR-0080); ``unverified`` marks numbers TheXEM
    extrapolated beyond the last mapped episode.
    """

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
    #: Titles a person removed from the alias list, each with the
    #: seasons it stood for so restoring it restores them: a refresh does not
    #: add back a provider title that normalizes like one. They never bind.
    #: None when a replacement does not state them, so storage keeps the held
    #: list, as it keeps the year.
    removed_aliases: tuple[TitleAlias, ...] | None = None
    #: Scene numbering a person entered, one entry per episode. A
    #: release or incoming file is matched by it first, as upstream matches a
    #: scene source. None when a replacement does not state it, so storage
    #: keeps the held entries of the episodes the record still has.
    scene_numbers: tuple[SceneNumber, ...] | None = None


def with_edited_aliases(record: TvRecord, aliases: tuple[TitleAlias, ...]) -> TvRecord:
    """The record with a person's alias list, remembering the titles they removed.

    A held title the list no longer names, by its normalized form, is
    remembered so the next refresh does not restore it from the provider; a
    remembered title the list names again is forgotten. A title whose season
    alone changed is not a removal. A title removed while it stood for several
    seasons is remembered once for each.
    """

    stated = {normalize_title(alias.title) for alias in aliases}
    removed: dict[str, tuple[TitleAlias, ...]] = {}
    for held in (record.removed_aliases or (), record.aliases):
        entries: dict[str, list[TitleAlias]] = {}
        for alias in held:
            key = normalize_title(alias.title)
            if key and key not in stated:
                # Spellings that bind alike are one title, so restoring it
                # brings back every season under it.
                found = entries.setdefault(key, [])
                found.append(replace(alias, title=found[0].title) if found else alias)
        # What the series last held says more than an earlier removal.
        removed.update({key: tuple(found) for key, found in entries.items()})
    return replace(
        record,
        aliases=aliases,
        removed_aliases=tuple(alias for found in removed.values() for alias in found),
    )


def with_episodes(record: TvRecord, episodes: tuple[EpisodeRecord, ...]) -> TvRecord:
    """The record with ``episodes``, keeping the scene numbers of those it still has.

    A refresh or a catalog repair rebuilds a held record with fewer episodes;
    the scene numbers it carries must not name the ones it dropped.
    """

    scene = record.scene_numbers
    if scene is not None:
        kept = {episode.item.key for episode in episodes}
        scene = tuple(entry for entry in scene if entry.episode in kept)
    return replace(record, episodes=episodes, scene_numbers=scene)


def _search_locator(
    episode: EpisodeRecord, scene: SceneNumber | None, scope: _TitleScope = _WHOLE_SERIES
) -> tuple[int, int]:
    """The season and number an indexer is asked for: the scene pair if entered.

    Under a title numbered from its own scene season, that season, with the
    number that reads back as this episode: the scene number when the episode
    is scene-numbered into the title's season, else TVDB's.
    """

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
    """One scope per season, or per episode for a lone one and every special.

    ``specials`` says the episodes are specials whatever season names them.
    """

    pairs = tuple(located)
    scopes: list[tuple[int, int | None]] = []
    for season in sorted({season for season, _ in pairs}):
        numbers = list(dict.fromkeys(number for at, number in pairs if at == season))
        if not specials and season != SPECIALS_SEASON and len(numbers) > 1:
            scopes.append((season, None))
        else:
            scopes.extend((season, number) for number in numbers)
    return scopes


@dataclass(frozen=True, slots=True)
class _SceneIndex:
    """Upstream's scene lookups over the entered numbers, each in
    episode order: ``FindEpisodesBySceneNumbering`` by season and episode and
    by absolute number, and ``GetEpisodesBySceneSeason``."""

    standard: dict[tuple[int, int], tuple[MediaItem, ...]]
    absolute: dict[int, tuple[MediaItem, ...]]
    seasons: dict[int, tuple[MediaItem, ...]]


_NO_SCENE = _SceneIndex({}, {}, {})


@dataclass(frozen=True, slots=True)
class _TvState:
    record: TvRecord
    standard: dict[tuple[int, int], MediaItem]
    absolute: dict[tuple[int | None, int], MediaItem]
    special_absolute: dict[tuple[int | None, float], MediaItem]
    dated: dict[tuple[date, int], MediaItem]
    episodes_by_item: dict[MediaItem, EpisodeRecord]
    scene: _SceneIndex = _NO_SCENE


# Release names spell Great Britain the way TVDB titles and scene names do.
_SCENE_COUNTRY = {"GB": "UK"}
_WORD_RE = re.compile(r"[^\W_]+")


def _country_aliases(record: TvRecord) -> tuple[str, ...]:
    """The title qualified by its origin country, as ``The Office (US)``.

    Upstream binds `The Office US S05E01` to the American series only because
    TVDB's title or a scene alias already carries the country, and its clean
    title drops the brackets. A provider such as TVmaze names both shows
    ``The Office``, so the country is supplied from the origin the provider
    states. A title that already ends with that country gains nothing.
    """

    country = record.original_country
    if not country:
        return ()
    spelling = _SCENE_COUNTRY.get(country, country)
    words: list[str] = _WORD_RE.findall(record.title)
    if words and words[-1].upper() in {country, spelling}:
        return ()
    return (f"{record.title} ({spelling})",)


# Bounds indexer fan-out: each title is one request per indexer (ADR-0054).
_MAX_SEARCH_TITLES = 8
# Alternate-title queries stop once a search holds this many queries per
# indexer; every scope's canonical-title query is always sent.
_MAX_SEARCH_QUERIES = 16
# How far ahead of today a release's air date may be before it is read as a
# misparse: the limit newer upstream (4cfd439cb) chose, wider than
# the emulated version's one day.
_EARLY_RELEASE_LIMIT = timedelta(days=14)

# With no declared preference, the season-episode reading wins — upstream's
# standard-series behavior. Absolute readings win only by declared preference.
_DEFAULT_SHAPE_ORDER: dict[InterpretationShape, int] = {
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


def _folder_seasons(folder: str) -> frozenset[int]:
    """Every season a folder name states, by the parser or by the season word."""

    stated = parse(folder)
    seasons = set(stated.episodes.seasons) if stated and stated.episodes else set()
    seasons.update(int(first or second) for first, second in _FOLDER_SEASON_RE.findall(folder))
    return frozenset(seasons)


def _is_pack(release: ParsedRelease) -> bool:
    """Whether a reading states whole seasons rather than numbered episodes.

    Upstream's ``ParsedEpisodeInfo.FullSeason``; an absolute-numbered batch
    lists its episodes and is not one. A season named by its own title states
    no number but is a whole season all the same.
    """

    episodes = release.episodes
    return (
        episodes is not None
        and episodes.is_full_season
        and (bool(episodes.seasons) or episodes.is_season_title)
        and not episodes.numbers
        and not episodes.absolute_numbers
    )


def _stated_shape(release: ParsedRelease) -> InterpretationShape:
    """The structural shape one interpretation states (ADR-0011 predicates).

    A dated reading is dated even if it carries numbers; an absolute reading
    is absolute even inside a season scope. The order of these checks mirrors
    how the readings are assembled, not a preference.
    """

    episodes = release.episodes
    if episodes is None:
        return InterpretationShape.UNNUMBERED
    if episodes.air_date is not None:
        return InterpretationShape.DATED_EPISODE
    if episodes.absolute_numbers or episodes.special_absolute_numbers:
        return InterpretationShape.ABSOLUTE_EPISODE
    return InterpretationShape.SEASON_EPISODE


@dataclass(frozen=True, slots=True)
class _TitleFacts:
    bindings: dict[str, _TitleScopes]
    #: Country-qualified titles derived from the record, bound like aliases.
    country_aliases: tuple[str, ...]


def _title_facts(record: TvRecord, held_titles: set[str]) -> _TitleFacts:
    canonical_binding = normalize_title(record.title)
    if not canonical_binding:
        raise ValueError("TV title binding must be non-blank")
    bindings: dict[str, _TitleScopes] = {canonical_binding: (_WHOLE_SERIES,)}
    for alias in record.aliases:
        key = normalize_title(alias.title)
        if not key:
            raise ValueError("TV alias must be non-blank")
        scope = _TitleScope(alias.season, alias.scene_season)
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
            bindings[key] = (_WHOLE_SERIES,)
            country_aliases.append(title)
    return _TitleFacts(bindings, tuple(country_aliases))


class TvModule(VideoContentClassifier):
    """Reconcile parser numbering facets against canonical episode records."""

    def __init__(
        self,
        owner: str,
        records: tuple[TvRecord, ...],
        naming: Mapping[str, str] | None = None,
        *,
        index_titles: bool = True,
        reader: ReleaseReader = DEFAULT_VIDEO_READER,
    ) -> None:
        """``index_titles=False`` defers the title bindings to first matching use.

        Normalizing every title and alias was most of a library load and no
        list read uses them. Records read back from the store were
        validated when written, so deferring loses no check there; a module
        built from new records keeps the default and refuses a blank or
        ambiguous title here.
        """

        if not owner.strip():
            raise ValueError("module owner must be non-blank")
        self._owner = owner
        self._reader = reader
        # Configured naming (ADR-0050); absent means the defaults, which are
        # the names this module rendered before naming was configurable.
        self._naming = resolve_values(NAMING.fields, naming)
        self._states: dict[str, _TvState] = {}
        for record in records:
            self._states[record.target.key] = self._build_state(record)
        self._title_facts: dict[str, _TitleFacts] | None = None
        self._presentations: tuple[TargetPresentation, ...] | None = None
        self._index: BindingIndex | None = None
        if index_titles:
            self._titles()

    @property
    def owner(self) -> str:
        return self._owner

    @property
    def reader(self) -> ReleaseReader:
        return self._reader

    @property
    def feed_categories(self) -> tuple[int, ...]:
        """The Newznab TV family; a parent category includes its children."""

        return (5000,)

    @property
    def feed_kinds(self) -> tuple[str, ...]:
        return (SEARCH_KIND_TV, SEARCH_KIND_ANIME)

    def possible_targets(
        self, release_value: str, neutral: tuple[ReleaseReading, ...]
    ) -> tuple[LibraryTarget, ...]:
        parsed = tuple(
            detail for reading in neutral if (detail := video_detail(reading)) is not None
        )
        return self._bindings().named(release_value, parsed)

    def _bindings(self) -> BindingIndex:
        """Every target's title bindings, indexed on first use.

        Discovery and the exact-title-first rule in :meth:`claims` read the
        same index, so both agree on which titles this module binds.
        """

        if self._index is None:
            titles = self._titles()
            self._index = BindingIndex(
                (state.record.target, titles[key].bindings) for key, state in self._states.items()
            )
        return self._index

    def _titles(self) -> dict[str, _TitleFacts]:
        """Every target's title bindings and derived titles, by key, built once."""

        if self._title_facts is None:
            records = tuple(state.record for state in self._states.values())
            # A derived country title never takes a match from a real one:
            # `Made` (IN) must not bind `madein` while another series is
            # titled `Made In`.
            held_titles = {
                key
                for record in records
                for title in (record.title, *(alias.title for alias in record.aliases))
                if (key := normalize_title(title))
            }
            self._title_facts = {
                record.target.key: _title_facts(record, held_titles) for record in records
            }
        return self._title_facts

    def targets(self) -> tuple[LibraryTarget, ...]:
        return tuple(state.record.target for state in self._states.values())

    def cleanup_descriptors(self) -> tuple[CleanupDescriptor, ...]:
        return tuple(
            CleanupDescriptor(
                state.record.target,
                state.record.title,
                (
                    "anime"
                    if state.record.preferred_shape is InterpretationShape.ABSOLUTE_EPISODE
                    else "series"
                ),
                EXTERNAL_KIND,
                tuple(
                    MetadataIdentifier(namespace, value)
                    for namespace, value in sorted(_record_identifiers(state.record).items())
                ),
                tuple(
                    CleanupItem(episode.item.key, (episode.season, episode.number))
                    for episode in state.record.episodes
                ),
            )
            for state in self._states.values()
        )

    def parser_context(self, target: LibraryTarget) -> TitleContext:
        state = self._state(target)
        record = state.record
        return TitleContext(
            record.title,
            aliases=(
                *(alias.title for alias in record.aliases),
                *self._titles()[record.target.key].country_aliases,
            ),
            preferred_shape=record.preferred_shape,
        )

    def sharing_title(self, target: LibraryTarget, title: str) -> tuple[TvRecord, ...]:
        """The other series that bind ``title`` as matching reads it.

        A season pack named only by a season-scoped title is claimed by none
        of them while another series binds the title too (see
        ``_resolve_items``), so the alias editor names them.
        """

        index = self._bindings()
        holders: dict[LibraryTarget, None] = {}
        # The keys a release named by the title states, as the guard reads them.
        for key in script_keys(normalize_title(title)):
            holders.update(dict.fromkeys(index.holders(key)))
        return tuple(self._states[holder.key].record for holder in holders if holder != target)

    def expand(self, target: LibraryTarget) -> tuple[MediaItem, ...]:
        return tuple(episode.item for episode in self._state(target).record.episodes)

    def lost_file_monitoring(
        self, target: LibraryTarget, item_keys: frozenset[str]
    ) -> MonitoringChange:
        """Upstream unmonitors each episode whose file left the disk."""

        del target
        return MonitoringChange(None, {key: False for key in sorted(item_keys)})

    def wanted_exclusions(self, target: LibraryTarget, today: date) -> WantedExclusions:
        """What upstream's Wanted lists leave out of this series.

        Missing (``EpisodeRepository.EpisodesWithoutFiles``) lists only aired
        episodes, specials included; Cutoff Unmet (``EpisodesWhereCutoffUnmet``)
        leaves season 0 out. Solarr keeps an air date without a time of day, so
        an episode dated today may not have aired yet, and an undated episode
        is unaired only in a series that dates its episodes at all: an
        imported catalog stored without dates still lists what it misses, as
        the search sweep already decides (ADR-0055).
        """

        episodes = self._state(target).record.episodes
        dated = any(episode.air_date is not None for episode in episodes)
        return WantedExclusions(
            unreleased=frozenset(
                episode.item.key
                for episode in episodes
                if unreleased(episode.air_date, dated, today)
            ),
            no_cutoff=frozenset(
                episode.item.key for episode in episodes if episode.season == SPECIALS_SEASON
            ),
        )

    def request_parts(self, metadata: MetadataResult) -> tuple[ItemGroup, ...] | None:
        """The seasons the metadata lists an episode in, specials never."""

        seasons = {episode.season for episode in metadata.episodes} - {SPECIALS_SEASON}
        return tuple(_season_group(season) for season in sorted(seasons))

    def requested_items(self, target: LibraryTarget, part: str | None) -> tuple[str, ...]:
        """The season's episodes; a series has no default edition to stand for it."""

        return tuple(
            episode.item.key
            for episode in self._state(target).record.episodes
            if episode.season != SPECIALS_SEASON and _season_group(episode.season).key == part
        )

    def request_refusal(
        self, target: LibraryTarget, metadata: MetadataResult, parts: Collection[str]
    ) -> str | None:
        """Refused where "season 2" may not mean the episodes the series holds."""

        # Imported here: the catalog rules are written over this module's records.
        from .tv_catalog import listing_refusal

        record = self._state(target).record
        try:
            refusal = listing_refusal(record, metadata)
        except ValueError as error:
            return str(error)
        if refusal is not None:
            return refusal
        unheld = sorted(part for part in parts if not self.requested_items(target, part))
        if unheld:
            return f"the series' episode catalog has no {', '.join(unheld)}"
        return None

    def future_items(self, target: LibraryTarget, today: date) -> frozenset[str]:
        """The episodes ``EpisodeChoice.FUTURE`` monitors, as when adding a series."""

        episodes = self._state(target).record.episodes
        seasons = {episode.season for episode in episodes}
        return frozenset(
            episode.item.key
            for episode in episodes
            if chosen_episode(
                EpisodeChoice.FUTURE,
                episode.season,
                episode.number,
                episode.air_date,
                seasons=seasons,
                today=today,
            )
        )

    def library_facts(
        self,
        target: LibraryTarget,
        metadata: MetadataResult | None,
        unmonitored: frozenset[str],
        today: date,
    ) -> TargetFacts:
        """A series' network, next airing and previous airing.

        As upstream's ``SeriesStatisticsRepository`` computes ``NextAiring``
        and ``PreviousAiring``: the earliest monitored episode airing now or
        later, and the latest monitored one that aired before now; unmonitored
        episodes count for neither. Air dates are stored to the day, so "now"
        is ``today``: an episode airing today is the next airing all day.
        """

        dated = tuple(
            episode.air_date
            for episode in self._state(target).record.episodes
            if episode.air_date is not None and episode.item.key not in unmonitored
        )
        upcoming = tuple(day for day in dated if day >= today)
        aired = tuple(day for day in dated if day < today)
        return TargetFacts(
            "" if metadata is None else metadata.network,
            min(upcoming) if upcoming else None,
            max(aired) if aired else None,
        )

    def presentations(self) -> tuple[TargetPresentation, ...]:
        # Built once: the records never change after construction, and every
        # whole-library read asks for all of them.
        if self._presentations is None:
            self._presentations = tuple(
                self._presentation(state.record) for state in self._states.values()
            )
        return self._presentations

    def presentation(self, target: LibraryTarget) -> TargetPresentation:
        return self._presentation(self._state(target).record)

    def _presentation(self, record: TvRecord) -> TargetPresentation:
        """A series reads as its title; its items are its episodes, in order.

        Its year is the one its metadata stated, never one invented
        from a first air date. The air date travels on the item instead, which
        is where the calendar wants it.
        """

        return TargetPresentation(
            record.target,
            PRESENTATION_KIND,
            record.title,
            sort_key(record.title),
            record.year,
            tuple(
                ItemPresentation(
                    episode.item,
                    f"S{episode.season:02d}E{episode.number:02d}",
                    (episode.season, episode.number),
                    episode.air_date,
                    _season_group(episode.season),
                    episode.title or None,
                )
                for episode in sorted(
                    record.episodes, key=lambda item: (item.season, item.number, item.item.key)
                )
            ),
        )

    def claims(
        self,
        evaluation: TargetEvaluation,
        interpretations: tuple[ReleaseReading, ...],
    ) -> frozenset[MediaClaim]:
        state = self._state(evaluation.target)
        record = state.record
        bindings = self._titles()[record.target.key].bindings
        pairs = tuple(
            (reading, detail)
            for reading in interpretations
            if (detail := video_detail(reading)) is not None
        )
        parsed_view = tuple(parsed for _, parsed in pairs)
        named = view_names_target(parsed_view, frozenset(bindings))
        # Exact title first, as upstream's series lookup: when another reading
        # of the name states a longer library title (`Black Clover 2nd Season`
        # as a series, or an alias of another or of this series), a reading
        # titled by its prefix (`Black Clover`, season 2) does not claim it.
        stated = {
            interpretation: release_title_keys(interpretation) for interpretation in parsed_view
        }
        bound_keys = self._bindings().keys
        claims: set[MediaClaim] = set()
        for reading, interpretation in pairs:
            # The whole stated title before its parts, as upstream tries
            # `SeriesTitle` before `AllTitles`: `The Office (US)` bound by
            # another series is not claimed through its part `The Office`.
            whole = normalize_title(interpretation.title)
            variants = set(script_keys(whole)) if whole else set[str]()
            if variants & bound_keys and not variants & bindings.keys():
                continue
            matched = stated[interpretation] & bindings.keys()
            longer = {
                key
                for other, keys in stated.items()
                if other is not interpretation
                for key in keys - stated[interpretation]
                if key in bound_keys
            }
            if matched and all(any(bound.startswith(key) for bound in longer) for key in matched):
                continue
            identity, scopes = interpretation_scope(
                evaluation,
                interpretation,
                bindings=bindings,
                target_is_named_in_view=named,
            )
            if not identity or interpretation.episodes is None:
                continue
            scoped = _in_scope(interpretation.episodes, scopes or (_WHOLE_SERIES,))
            if scoped is None:
                continue
            episodes, season_scope = scoped
            items = self._resolve_items(state, interpretation, episodes, season_scope)
            if items and self._within_season_scope(state, items, season_scope):
                claims.add(MediaClaim(record.target, reading, items))
        return frozenset(claims)

    def select(
        self, target: LibraryTarget, claims: frozenset[MediaClaim]
    ) -> tuple[MediaClaim, ...]:
        """Best-first: the record's preferred shape wins, then the default
        shape order, then sorted item keys for determinism (ADR-0023)."""

        preferred = self._state(target).record.preferred_shape

        def rank(claim: MediaClaim) -> tuple[int, int, tuple[str, ...]]:
            shape = _stated_shape(claim.interpretation)
            return (
                0 if shape is preferred else 1,
                _DEFAULT_SHAPE_ORDER[shape],
                tuple(sorted(item.key for item in claim.items)),
            )

        return tuple(sorted((claim for claim in claims if claim.target == target), key=rank))

    def search_query(self, items: tuple[MediaItem, ...]) -> str:
        return self.search_queries(items)[0].query

    def search_queries(self, items: tuple[MediaItem, ...]) -> tuple[IndexerQuery, ...]:
        """Upstream's season and episode searches, each under every title.

        Several episodes of one numbered season are a season search
        (``Title S01``, season and no episode); a single episode, and every
        special, an episode search (``ReleaseSearchService.SeasonSearch``,
        ``SearchSpecial``). Every scope runs under the canonical title
        first; aliases scoped to every requested TVDB season, at most eight
        distinct spellings (ADR-0054), follow title by title until the search
        holds sixteen queries, so an alias never delays a scope's canonical
        query. The series identifiers ride on the canonical title's queries
        only, where an adapter tries them before the title. An
        absolute-numbered series searches as anime, as upstream's series type
        picks an indexer's anime categories.

        An episode with scene numbering entered is searched by its scene
        season and number, and a season search by the scene season its
        episodes are numbered into, as upstream searches
        ``SceneSeasonNumber ?? SeasonNumber``. Episodes sharing a
        scene number are one query. An alias that states the season its own
        releases use is searched with that season instead. One that
        stands for several seasons is searched by each entry for the requested
        season.
        """

        record, episodes = self._items_episodes(items)
        seasons = {episode.season for episode in episodes}
        titles = [(record.title, _WHOLE_SERIES)]
        spellings = {normalize_title(record.title)}
        listed = Counter(normalize_title(alias.title) for alias in record.aliases)
        for alias in record.aliases:
            if alias.season is not None and seasons != {alias.season}:
                continue
            normalized = normalize_title(alias.title)
            if not normalized or (
                normalized not in spellings and len(spellings) == _MAX_SEARCH_TITLES
            ):
                continue
            scope = _TitleScope(alias.season, alias.scene_season)
            if listed[normalized] > 1:
                # The season asked for is what picks this entry when the
                # release is read back, so it is stated even where it is TVDB's.
                scope = replace(scope, scene_season=scope.first)
            titles.append((alias.title, scope))
            spellings.add(normalized)
        scene = {entry.episode: entry for entry in record.scene_numbers or ()}

        def scopes(title: _TitleScope) -> list[tuple[int, int | None]]:
            return _search_scopes(
                (
                    _search_locator(episode, scene.get(episode.item.key), title)
                    for episode in episodes
                ),
                specials=title.season == SPECIALS_SEASON,
            )

        identifiers = tuple(
            MetadataIdentifier(namespace, value)
            for namespace, value in _record_identifiers(record).items()
        )
        kind = (
            SEARCH_KIND_ANIME
            if record.preferred_shape is InterpretationShape.ABSOLUTE_EPISODE
            else SEARCH_KIND_TV
        )
        queries = [
            IndexerQuery(
                f"{title} S{season:02d}" + ("" if number is None else f"E{number:02d}"),
                self.feed_categories,
                title=title,
                season=season,
                episode=number,
                identifiers=() if index else identifiers,
                kind=kind,
            )
            for index, (title, scope) in enumerate(titles)
            for season, number in scopes(scope)
        ]
        return tuple(queries[: max(len(scopes(_WHOLE_SERIES)), _MAX_SEARCH_QUERIES)])

    def claim_mismatch(self, claim: MediaClaim, requested: frozenset[MediaItem]) -> str | None:
        """A pack of the specials is never this request's release: specials are
        searched one by one (``SearchSpecial``), never as a season."""

        del requested
        if _is_pack(claim.interpretation) and self._claim_seasons(claim) == {SPECIALS_SEASON}:
            return "specials are never taken as a season pack"
        return None

    def claim_refusal(
        self, claim: MediaClaim, requested: frozenset[MediaItem], today: date
    ) -> str | None:
        """Upstream's ``MultiSeasonSpecification``, then its
        ``SingleEpisodeSearchMatchSpecification`` and ``FullSeasonSpecification``
        for a season pack.

        A pack of several seasons is never grabbed automatically; a person who
        chooses it imports every season, each file as the episodes it names
        (:meth:`import_refusal`), as upstream's v5 prerelease line does
        (upstream #8938, #9075). A pack is not the answer to one
        episode it covers more than. A pack
        with an episode not yet aired is refused, as upstream refuses one
        whose episode airs more than 24 hours from now or has no air date.
        Solarr keeps a date without a time, so an episode is unaired as the
        Wanted lists decide (``unreleased``, ADR-0058): dated today or later,
        or undated in a series that dates its episodes.

        A release dated more than 14 days after today is refused first: an early release a few days
        ahead of its air date is real,
        one weeks ahead is a misread name. Upstream's parser refuses to read
        such a date at all; the emulated version allows one day, and 14 is
        the limit upstream later chose (commit 4cfd439cb), kept here
        deliberately so a release a few days early is not lost.
        ``solarr_parser`` reads any date, so the decision is made here
        (ADR-0001 amendment).
        """

        dated = claim.interpretation.episodes
        if (
            dated is not None
            and dated.air_date is not None
            and dated.air_date > today + _EARLY_RELEASE_LIMIT
        ):
            return (
                f"dated {dated.air_date.isoformat()}, more than "
                f"{_EARLY_RELEASE_LIMIT.days} days ahead: read as a misparsed name"
            )
        if len(self._claim_seasons(claim)) > 1:
            return (
                "a pack of several seasons is not grabbed automatically; "
                "grab it from a manual search to import every season"
            )
        if not _is_pack(claim.interpretation):
            return None
        if len(requested) == 1 and frozenset(claim.items) != requested:
            return "a full season pack, not the requested episode"
        state = self._state(claim.target)
        dated = any(episode.air_date is not None for episode in state.record.episodes)
        if any(
            unreleased(state.episodes_by_item[item].air_date, dated, today) for item in claim.items
        ):
            return "the full season pack includes episodes that have not aired yet"
        return None

    def claim_preference(self, claim: MediaClaim) -> tuple[int, ...]:
        """Upstream's ``DownloadDecisionComparer.CompareEpisodeCount``: a full
        season first, then fewer episodes, or more for an absolute-numbered
        (anime) series; then ``CompareEpisodeNumber``: the lowest first
        episode number first (``MinOrDefault``, so none counts as 0)."""

        count = len(claim.items)
        state = self._state(claim.target)
        anime = state.record.preferred_shape is InterpretationShape.ABSOLUTE_EPISODE
        first = min((state.episodes_by_item[item].number for item in claim.items), default=0)
        return (int(_is_pack(claim.interpretation)), count if anime else -count, -first)

    def claim_pack(self, claim: MediaClaim) -> str | None:
        """A release of whole seasons, as upstream asks ``FullSeason``; a
        multi-episode release or an absolute-numbered batch is not one."""

        return "episodes" if _is_pack(claim.interpretation) else None

    def _claim_seasons(self, claim: MediaClaim) -> set[int]:
        episodes = self._state(claim.target).episodes_by_item
        return {episodes[item].season for item in claim.items}

    def import_refusal(
        self, requested: frozenset[MediaItem], own: MediaClaim | None, folder: str
    ) -> str | None:
        """Upstream's ``FullSeasonSpecification`` and ``MultiSeasonPackSpecification``.

        One video whose own name reads as a whole season is a misread, never
        the season, and nothing it would have replaced is superseded.

        By the second (#9075), a file of a transfer that spans several seasons is imported only as
        the episodes its own name places in a season: a name with no season
        of its own (``Show.E05``, read as season 1 like upstream's mini-series
        reading) or none at all would be guessed into the wrong season and
        could replace a good file there. An absolute number counts as
        a season only in a series numbered that way, and it must not map out
        of the season its ``Season N`` folder names, since packs restart
        absolute numbering per season. The folder season is compared with the
        TVDB season alone, not entered scene numbering: a folder named
        by a scene season (``Season 2`` holding TVDB S01E14 as ``- 14``) is
        refused, never placed by a guess. A transfer of one season keeps its
        folder readings (ADR-0047 Decision 3).
        """

        episodes = None if own is None else own.interpretation.episodes
        if episodes is not None and episodes.is_full_season:
            return (
                "single episode file contains all episodes in seasons; "
                "review the file name or import it manually"
            )
        if not requested:
            return None
        state = self._state(next(iter(requested)).target)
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
            # A folder that names a season in any spelling decides: one the
            # parser cannot reduce to a single season (``Show - S02 - 1080p``)
            # is refused, not ignored, or a ``- 01`` under it would be read
            # as the series' first episode. A folder naming no season leaves
            # the absolute number to stand, as in a batch numbered through.
            seasons = _folder_seasons(folder)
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

    def restates_grab(self, own: MediaClaim, grabbed: ReleaseReading) -> bool:
        """``Show S02E11`` holding ``Show 2nd Season - 11`` (ADR-0061).

        Where that whole title is an alias of the series, no season is read
        from it and 11 counts from the first season. The title must name the
        grabbed season, so a true absolute number keeps its own episode.
        """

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
            and _folder_seasons(own.interpretation.title) == set(release.seasons)
        )

    def import_layout(
        self, items: tuple[MediaItem, ...], file: FileFacts | None = None
    ) -> PurePosixPath:
        # Titles are canonical record data, never the release spelling; only
        # the file tokens describe the file (ADR-0050 Decision 9).
        record, episodes = self._items_episodes(items)
        seasons = {episode.season for episode in episodes}
        if len(seasons) != 1:
            raise ValueError("an episode import covers exactly one season")
        season = seasons.pop()
        naming = self._naming
        identifiers = _record_identifiers(record)
        folder = NAMING.folder_name(naming, record.title, None, identifiers)
        season_values = _series_values(record.title, identifiers) | _year_values(
            record.title, record.year
        )
        season_values["season"] = number_value(season)
        season_template = naming[SPECIALS_FOLDER if season == SPECIALS_SEASON else SEASON_FOLDER]
        season_folder = render_segment(season_template, season_values, cleaning_of(naming))
        name = _episode_file(naming, record, episodes, season_values, file)
        return PurePosixPath(folder) / season_folder / name

    def runtime_minutes(
        self, items: tuple[MediaItem, ...], metadata: MetadataResult | None
    ) -> int | None:
        """Minutes these episodes run, summed, or None when any is unknown (ADR-0048).

        Each episode uses its own runtime and otherwise the series' typical
        one, so a season pack's size is judged against the whole season. A
        special is not judged at all, as upstream skips specials, and one
        episode with no runtime from either source leaves the sum unknown
        rather than partial: a partial sum would make a maximum falsely tight.
        """

        _record, episodes = self._items_episodes(items)
        if metadata is None:
            return None
        known = {
            (episode.season, episode.number): episode.runtime_minutes
            for episode in metadata.episodes
        }
        total = 0
        for episode in episodes:
            if episode.season == SPECIALS_SEASON:
                return None
            minutes = known.get((episode.season, episode.number)) or metadata.runtime_minutes
            if not minutes:
                return None
            total += minutes
        return total

    def _items_episodes(
        self, items: tuple[MediaItem, ...]
    ) -> tuple[TvRecord, tuple[EpisodeRecord, ...]]:
        if not items:
            raise ValueError("at least one item is required")
        targets = {item.target for item in items}
        if len(targets) != 1:
            raise ValueError("items belong to more than one target")
        state = self._state(items[0].target)
        episodes: list[EpisodeRecord] = []
        for item in items:
            episode = state.episodes_by_item.get(item)
            if episode is None:
                raise LookupError("an episode is not part of this series")
            episodes.append(episode)
        episodes.sort(key=lambda episode: (episode.season, episode.number))
        return state.record, tuple(episodes)

    def _resolve_items(
        self,
        state: _TvState,
        interpretation: ParsedRelease,
        episodes: Episodes,
        season_scope: int | None,
    ) -> tuple[MediaItem, ...] | None:
        """The items ``episodes`` names: the interpretation's, in TVDB seasons."""

        resolved: list[tuple[MediaItem, ...]] = []

        if episodes.numbers:
            if len(episodes.seasons) != 1:
                return None
            standard = self._standard_items(
                state, episodes.seasons[0], episodes.numbers, season_scope
            )
            if standard is None:
                return None
            resolved.append(standard)
        elif episodes.is_full_season and (episodes.seasons or episodes.is_season_title):
            # A season named by its own title is the season its matched title
            # is scoped to, as upstream maps it through its scene mapping; a
            # title scoped to no season names no season (a wrong pack
            # reading replaces good files).
            if episodes.is_season_title:
                # The title is all such a name states, so it must be this
                # series' alone: where another series binds it too, that
                # series reads no season in it and makes no claim, and this
                # one would be the only claimant of what may be the other's
                # release.
                if season_scope is None or self._bindings().shared(
                    release_title_keys(interpretation)
                ):
                    return None
                # An alias season is a TVDB season (ADR-0075), not a scene one.
                season_items = self._season_items(
                    state, {season_scope}, scene=False, season_scope=season_scope
                )
            else:
                season_items = self._season_items(
                    state, set(episodes.seasons), scene=True, season_scope=season_scope
                )
            if season_items is None:
                return None
            resolved.append(season_items)

        if episodes.absolute_numbers:
            absolute = self._absolute_items(state, episodes, season_scope)
            if absolute is None:
                return None
            resolved.append(absolute)
        if episodes.special_absolute_numbers:
            specials = self._lookup_all(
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

    @staticmethod
    def _standard_items(
        state: _TvState, season: int, numbers: tuple[int, ...], season_scope: int | None
    ) -> tuple[MediaItem, ...] | None:
        """Upstream's ``GetStandardEpisodes`` for a scene source.

        Each number is looked up in the entered scene numbering first and, when
        no episode has that scene number, in TVDB's. A scene number outside the
        season of a season-scoped title is a miss: that season is a TVDB season
        (ADR-0075), so the title names TVDB's episode. Upstream skips a number
        it cannot find; here the whole reading fails, as every Solarr lookup
        does.
        """

        items: list[MediaItem] = []
        for number in numbers:
            scene = state.scene.standard.get((season, number), ())
            if scene and TvModule._within_season_scope(state, scene, season_scope):
                items.extend(scene)
                continue
            item = state.standard.get((season, number))
            if item is None:
                return None
            items.append(item)
        return tuple(items)

    @staticmethod
    def _season_items(
        state: _TvState, seasons: set[int], *, scene: bool, season_scope: int | None
    ) -> tuple[MediaItem, ...] | None:
        """Every episode of each season, or None when one has none.

        For a scene source a season the entered scene numbers name is the
        episodes numbered into it, as upstream's ``GetEpisodesBySceneSeason``
        comes before its season lookup. That includes the episodes
        with no entered pair, by their TVDB pair (``_scene_index``). Scene
        episodes outside the season of a season-scoped title are a miss, as for
        standard numbers: the title names the TVDB season.
        """

        items: list[MediaItem] = []
        for season in sorted(seasons):
            found = state.scene.seasons.get(season, ()) if scene else ()
            if not found or not TvModule._within_season_scope(state, found, season_scope):
                found = tuple(
                    episode.item for episode in state.record.episodes if episode.season == season
                )
            if not found:
                return None
            items.extend(found)
        return tuple(items)

    @staticmethod
    def _absolute_items(
        state: _TvState, episodes: Episodes, season_scope: int | None
    ) -> tuple[MediaItem, ...] | None:
        """Upstream's ``GetAnimeEpisodes`` order for absolute numbers.

        A season from a season-scoped alias (upstream's scene season) or, failing
        that, a parsed season above 1 with no episode numbers (``Title Season 2
        - 02``, ``Title 2nd Season - 02``) reads the number as that season's
        episode: an entered scene episode of that season first, then
        TVDB's. With no such season the number is an entered scene absolute
        number first, unless several episodes share it, as upstream allows
        several only behind a scene mapping. Failing those, it is an absolute
        number: within the alias season, else series-wide. As for standard
        numbers, a scene episode outside the alias season is a miss.

        Trade-offs (docs/divergences.md D-17): an alias season is the
        TVDB season, not upstream's scene season. So where a later season
        continues the absolute count (season 2 holding absolute 13-36) and no
        scene numbering is entered, `Alias - 13` is S02E13, as upstream reads
        it without XEM, not S02E01. Upstream applies this order only to scene
        sources, not to files already in the series folder; every Solarr
        caller resolves a release or an incoming file, so none is excluded.
        """

        season = season_scope
        if season is None and len(episodes.seasons) == 1 and not episodes.numbers:
            season = episodes.seasons[0] if episodes.seasons[0] > 1 else None
        items: list[MediaItem] = []
        for number in episodes.absolute_numbers:
            found: tuple[MediaItem, ...] = ()
            if season is not None:
                found = state.scene.standard.get((season, number), ())
                if not TvModule._within_season_scope(state, found, season_scope):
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

    @staticmethod
    def _lookup_all(
        index: dict[LocatorT, MediaItem], keys: tuple[LocatorT, ...]
    ) -> tuple[MediaItem, ...] | None:
        items: list[MediaItem] = []
        for key in keys:
            item = index.get(key)
            if item is None:
                return None
            items.append(item)
        return tuple(items)

    @staticmethod
    def _within_season_scope(
        state: _TvState, items: tuple[MediaItem, ...], season_scope: int | None
    ) -> bool:
        if season_scope is None:
            return True
        return all(state.episodes_by_item[item].season == season_scope for item in items)

    def _state(self, target: LibraryTarget) -> _TvState:
        if target.owner != self.owner:
            raise ValueError("target belongs to another module")
        try:
            return self._states[target.key]
        except KeyError as error:
            raise LookupError("this title is not in the library") from error

    def _build_state(self, record: TvRecord) -> _TvState:
        if record.target.owner != self.owner:
            raise ValueError("TV record target belongs to another module")
        if record.target.key in self._states:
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
            self._insert_unique(standard, (episode.season, episode.number), episode.item)
            for number in episode.absolute_numbers:
                if number < 0:
                    raise ValueError("absolute locators must not use negative sentinels")
                self._insert_unique(absolute, (episode.season, number), episode.item)
                absolute_candidates.setdefault(number, []).append(episode.item)
            for number in episode.special_absolute_numbers:
                if number < 0:
                    raise ValueError("absolute locators must not use negative sentinels")
                self._insert_unique(special_absolute, (episode.season, number), episode.item)
                special_candidates.setdefault(number, []).append(episode.item)
            if episode.air_date is not None:
                key = (episode.air_date, episode.daily_part)
                dated_candidates.setdefault(key, []).append(episode.item)

        # A date is not an invariant the way (season, number) is: series
        # routinely release several episodes on one day — minisodes, double
        # bills, a season dumped at once — and such a series is well-formed.
        # So a shared date costs the dated lookup, not the record: index only
        # the dates exactly one episode holds and leave the rest unresolvable,
        # exactly as unscoped absolute numbers are handled below.
        for locator, items in dated_candidates.items():
            if len(items) == 1:
                dated[locator] = items[0]

        for number, items in absolute_candidates.items():
            if len(items) == 1:
                absolute[(None, number)] = items[0]
        for number, items in special_candidates.items():
            if len(items) == 1:
                special_absolute[(None, number)] = items[0]

        return _TvState(
            record,
            standard,
            absolute,
            special_absolute,
            dated,
            episode_by_item,
            self._scene_index(record),
        )

    @staticmethod
    def _scene_index(record: TvRecord) -> _SceneIndex:
        entries = record.scene_numbers or ()
        if not entries:
            return _NO_SCENE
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
            if entry.source not in _SCENE_SOURCES:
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
        # entered episode holds that pair. So a pack of the first half of a
        # split season is not the whole TVDB season, and a special entered as
        # a season's last episode does not stand for the whole season.
        paired = {key for keys in standard.values() for key in keys}
        for episode in record.episodes if standard else ():
            if episode.item.key not in paired and (episode.season, episode.number) not in standard:
                seasons.setdefault(episode.season, []).append(episode.item.key)

        def ordered(keys: list[str]) -> tuple[MediaItem, ...]:
            return tuple(items[key] for key in sorted(keys, key=order.__getitem__))

        return _SceneIndex(
            {locator: ordered(keys) for locator, keys in standard.items()},
            {number: ordered(keys) for number, keys in absolute.items()},
            {season: ordered(keys) for season, keys in seasons.items()},
        )

    @staticmethod
    def _insert_unique(index: dict[LocatorT, MediaItem], key: LocatorT, item: MediaItem) -> None:
        if key in index:
            raise ValueError(f"ambiguous episode locator: {key!r}")
        index[key] = item


# -- configurable naming (ADR-0050) ------------------------------------------

SERIES_FOLDER = "series_folder"
SEASON_FOLDER = "season_folder"
SPECIALS_FOLDER = "specials_folder"
STANDARD_EPISODE = "standard_episode"
DAILY_EPISODE = "daily_episode"
ANIME_EPISODE = "anime_episode"
MULTI_EPISODE_STYLE = "multi_episode_style"

#: Upstream's ``MultiEpisodeStyle`` members, in its numbering order.
MULTI_EPISODE_STYLES = ("extend", "duplicate", "repeat", "scene", "range", "prefixed_range")

_TITLE_TOKENS = (
    TokenRule("Series Title"),
    TokenRule("Series CleanTitle"),
    TokenRule("Series TitleThe"),
    TokenRule("Series CleanTitleThe"),
    TokenRule("Series TitleFirstCharacter"),
)
_ID_TOKENS = (TokenRule("TvdbId"), TokenRule("TmdbId"), TokenRule("ImdbId"))
# The series record keeps its metadata year, so year tokens name
# season folders and files as well as the series folder.
_YEAR_TOKENS = (
    TokenRule("Series Year"),
    TokenRule("Series TitleYear"),
    TokenRule("Series CleanTitleYear"),
    TokenRule("Series TitleTheYear"),
    TokenRule("Series CleanTitleTheYear"),
)
_SERIES_FOLDER_TOKENS = (*_TITLE_TOKENS, *_YEAR_TOKENS, *_ID_TOKENS)
_SEASON_FOLDER_TOKENS = (
    *_TITLE_TOKENS,
    *_YEAR_TOKENS,
    *_ID_TOKENS,
    TokenRule("season", numeric=True),
)
_EPISODE_TOKENS = (
    *_SEASON_FOLDER_TOKENS,
    TokenRule("episode", numeric=True),
    TokenRule("absolute", numeric=True),
    TokenRule("Air Date"),
    TokenRule("Episode Title"),
    TokenRule("Episode CleanTitle"),
    *FILE_TOKENS,
)
_EPISODE_TITLE_TOKENS = ("Episode Title", "Episode CleanTitle")
_TITLE_KEYS = frozenset(
    {
        "seriestitle",
        "seriescleantitle",
        "seriestitlethe",
        "seriescleantitlethe",
        "seriestitleyear",
        "seriescleantitleyear",
        "seriestitletheyear",
        "seriescleantitletheyear",
    }
)
_NUMBERED = frozenset({"season", "episode"})

_DEFAULT_EPISODE = "{Series Title} - S{season:00}E{episode:00}"

# Upstream's patterns for the numbering run a multi-episode style rewrites.
# .NET lets both separators share a name and reads the later capture; Python
# names them apart and prefers the trailing one the same way.
_SEASON_EPISODE = re.compile(
    r"(?P<before>(?<=\})[- ._]+?)?"
    r"(?P<pattern>s?\{season(?::0+)?\}(?P<joiner>[- ._]?[ex])(?P<episode>\{episode(?::0+)?\}))"
    r"(?P<after>[- ._]+?(?=\{))?",
    re.IGNORECASE,
)
_ABSOLUTE_PATTERN = re.compile(
    r"(?P<before>(?<=\})[- ._]+?)?(?P<pattern>\{absolute(?::0+)?\})(?P<after>[- ._]+?(?=\{))?",
    re.IGNORECASE,
)
_EPISODE_NUMBER = re.compile(r"\{episode(?::(?P<format>0+))?\}", re.IGNORECASE)
_ABSOLUTE_NUMBER = re.compile(r"\{absolute(?::(?P<format>0+))?\}", re.IGNORECASE)
_SEASON_NUMBER = re.compile(r"\{season(?::(?P<format>0+))?\}", re.IGNORECASE)


def _padded(value: int, width: str | None) -> str:
    return f"{value:0{len(width) if width else 1}d}"


def _numbered(pattern: str, regex: re.Pattern[str], value: int) -> str:
    return regex.sub(lambda match: _padded(value, match.group("format")), pattern)


def _record_identifiers(record: TvRecord) -> dict[str, str]:
    identifiers: dict[str, str] = {}
    if record.tvdb_id is not None:
        identifiers["tvdb"] = str(record.tvdb_id)
    if record.tmdb_id is not None:
        identifiers["tmdb"] = str(record.tmdb_id)
    if record.imdb_id is not None:
        identifiers["imdb"] = record.imdb_id
    return identifiers


def _series_values(title: str, identifiers: Mapping[str, str]) -> dict[str, Value]:
    return {
        "Series Title": text_value(title),
        "Series CleanTitle": text_value(clean_title(title)),
        "Series TitleThe": text_value(title_the(title)),
        "Series CleanTitleThe": text_value(clean_title_the(title)),
        "Series TitleFirstCharacter": text_value(title_first_character(title_the(title))),
        "TvdbId": text_value(identifiers.get("tvdb")),
        "TmdbId": text_value(identifiers.get("tmdb")),
        "ImdbId": text_value(identifiers.get("imdb")),
    }


def _year_values(title: str, year: int | None) -> dict[str, Value]:
    """Upstream's series year tokens, from the record's metadata year."""

    return {
        "Series Year": text_value(None if year is None else str(year)),
        "Series TitleYear": text_value(title_year(title, year)),
        "Series CleanTitleYear": text_value(clean_title(title_year(title, year))),
        "Series TitleTheYear": text_value(title_year(title_the(title), year)),
        "Series CleanTitleTheYear": text_value(
            f"{clean_title_the(title)} {year}" if year else clean_title_the(title)
        ),
    }


# Upstream's episode-title helpers (``FileNameBuilder``): trailing
# ``(1)``/``Part 2`` dropped when several episodes share a title, and the
# characters ``GetEpisodeTitles`` trims.
_MULTI_PART = re.compile(r"(?:\:?\s?(?:\(\d+\)|(Part|Pt\.?)\s?\d+))$", re.IGNORECASE)
_TITLE_TRIM = " .?"
#: A file name is one path segment; upstream keeps it within 255 bytes,
#: extension included. The suffix is appended after naming, so room is kept
#: for the longest container extension an import writes (``.m2ts``).
_MAX_SEGMENT_BYTES = 255
_EXTENSION_ALLOWANCE = len(".m2ts")
# Upstream's ``{ellipsis}``: a placeholder until the segment is sanitized, so
# the trailing-dot trim cannot eat a shortened title's ``...``.
_ELLIPSIS = "\ue000"
_TITLE_MARK = "\ue001"


def _episode_titles(episodes: tuple[EpisodeRecord, ...]) -> list[str]:
    if len(episodes) == 1:
        return [episodes[0].title.rstrip(_TITLE_TRIM)]
    trimmed = [episode.title.rstrip(_TITLE_TRIM) for episode in episodes]
    titles = list(dict.fromkeys(_MULTI_PART.sub("", title).strip() for title in trimmed))
    if all(not title.strip() for title in titles):
        titles = list(dict.fromkeys(trimmed))
    return titles


def _byte_length(text: str) -> int:
    return len(text.encode())


def _joined_titles(titles: list[str], separator: str, max_length: int) -> str:
    """Upstream's ``GetEpisodeTitle``: joined titles, shortened to fit."""

    joined = f" {separator} ".join(titles)
    if _byte_length(joined) <= max_length:
        return joined
    first = titles[0]
    if len(titles) >= 2 and _byte_length(first) + _byte_length(titles[-1]) + 3 <= max_length:
        return f"{first.rstrip(' .')}{_ELLIPSIS}{titles[-1]}"
    if len(titles) > 1 and _byte_length(first) + 3 <= max_length:
        return f"{first.rstrip(' .')}{_ELLIPSIS}"
    if len(titles) == 1 and _byte_length(first) <= max_length:
        return first
    cut = first.encode()[: max(0, max_length - 3)].decode(errors="ignore")
    return f"{cut.rstrip(' .')}{_ELLIPSIS}"


def _episode_title_values(
    template: str,
    values: Mapping[str, Value],
    episodes: tuple[EpisodeRecord, ...],
    cleaning: Cleaning,
) -> dict[str, Value]:
    """The episode-title tokens, shortened so the file name fits one segment."""

    # Measured with a stand-in rather than blank titles: an empty token would
    # take its stranded separators with it, which the titled name keeps.
    marked = {name: text_value(_TITLE_MARK) for name in _EPISODE_TITLE_TOKENS}
    without = render_template(template, {**values, **marked}, cleaning)
    used = _byte_length(without) - without.count(_TITLE_MARK) * _byte_length(_TITLE_MARK)
    room = _MAX_SEGMENT_BYTES - _EXTENSION_ALLOWANCE - used
    # Cleaned before they are measured, so a colon spelled `` - `` cannot
    # grow a shortened name back past the limit; cleaning again is a no-op.
    titles = _episode_titles(episodes)
    return {
        "Episode Title": text_value(
            _joined_titles([clean_value(title, cleaning) for title in titles], "+", room)
        ),
        "Episode CleanTitle": text_value(
            _joined_titles(
                [clean_value(clean_title(title), cleaning) for title in titles], "and", room
            )
        ),
    }


def _uses_absolute(record: TvRecord, episodes: tuple[EpisodeRecord, ...]) -> bool:
    return record.preferred_shape is InterpretationShape.ABSOLUTE_EPISODE and all(
        episode.absolute_numbers for episode in episodes
    )


def _episode_template(
    naming: Mapping[str, str], record: TvRecord, episodes: tuple[EpisodeRecord, ...]
) -> str:
    """Which episode template applies: the series' declared numbering picks it.

    Upstream picks by series type; a Solarr series states its numbering as a
    preferred interpretation shape, which is the same fact. A dated or
    absolute series whose episodes lack that numbering falls back to the
    standard template, as upstream falls back to season and episode.
    """

    if _uses_absolute(record, episodes):
        return naming[ANIME_EPISODE]
    if record.preferred_shape is InterpretationShape.DATED_EPISODE and all(
        episode.air_date is not None for episode in episodes
    ):
        return naming[DAILY_EPISODE]
    return naming[STANDARD_EPISODE]


def _range(episodes: tuple[EpisodeRecord, ...]) -> tuple[EpisodeRecord, ...]:
    return episodes[:1] + episodes[-1:] if len(episodes) > 1 else episodes


def _expand_season_episodes(template: str, episodes: tuple[EpisodeRecord, ...], style: str) -> str:
    """Rewrite each season/episode run for several episodes, as upstream does."""

    seen: set[str] = set()
    for match in _SEASON_EPISODE.finditer(template):
        pattern = match.group("pattern")
        if pattern in seen:
            continue
        seen.add(pattern)
        separator = match.group("after") or match.group("before") or ""
        joiner = match.group("joiner")
        numbered = match.group("episode")
        chosen = episodes
        if style == "duplicate":
            repeated = separator + pattern
        elif style == "repeat":
            repeated = joiner + numbered
        elif style == "scene":
            repeated = "-" + joiner + numbered
        elif style == "range":
            repeated = "-" + numbered
            chosen = _range(episodes)
        elif style == "prefixed_range":
            repeated = "-" + joiner + numbered
            chosen = _range(episodes)
        else:
            repeated = "-" + numbered
        rendered = "".join(
            _numbered(pattern if index == 0 else repeated, _EPISODE_NUMBER, episode.number)
            for index, episode in enumerate(chosen)
        )
        template = template.replace(pattern, _numbered(rendered, _SEASON_NUMBER, chosen[0].season))
    return template


def _expand_absolutes(
    template: str, episodes: tuple[EpisodeRecord, ...], style: str, *, rendered: bool
) -> str:
    """Rewrite each absolute run, or drop it where absolute numbering is not used."""

    seen: set[str] = set()
    for match in _ABSOLUTE_PATTERN.finditer(template):
        pattern = match.group("pattern")
        if pattern in seen:
            continue
        seen.add(pattern)
        if not rendered:
            template = template.replace(pattern, "")
            continue
        raw = match.group("after") or match.group("before") or ""
        separator = raw if raw.strip() else "-"
        chosen = episodes
        if style == "duplicate":
            repeated = separator + pattern
        elif style == "repeat":
            repeated = (separator.strip() or " ") + pattern
        elif style in ("range", "prefixed_range"):
            repeated = "-" + pattern
            chosen = _range(episodes)
        else:
            repeated = "-" + pattern
        numbers = "".join(
            _numbered(
                pattern if index == 0 else repeated,
                _ABSOLUTE_NUMBER,
                episode.absolute_numbers[0],
            )
            for index, episode in enumerate(chosen)
        )
        template = template.replace(pattern, _numbered(numbers, _SEASON_NUMBER, chosen[0].season))
    return template


def _episode_file(
    naming: Mapping[str, str],
    record: TvRecord,
    episodes: tuple[EpisodeRecord, ...],
    season_values: Mapping[str, Value],
    file: FileFacts | None = None,
) -> str:
    style = naming[MULTI_EPISODE_STYLE]
    template = _episode_template(naming, record, episodes)
    template = _expand_season_episodes(template, episodes, style)
    template = _expand_absolutes(
        template, episodes, style, rendered=_uses_absolute(record, episodes)
    )
    first, last = episodes[0], episodes[-1]
    values = dict(season_values)
    if len(episodes) > 1:

        def episode_range(custom: str | None) -> str:
            return f"{_padded(first.number, custom)}-{_padded(last.number, custom)}"

        values["episode"] = episode_range
    else:
        values["episode"] = number_value(first.number)
    aired = first.air_date
    values["Air Date"] = text_value(
        "Unknown" if aired is None else aired.isoformat().replace("-", " ")
    )
    # Upstream spells an anime revision as its version (``v2``), any other as Proper.
    anime = _uses_absolute(record, episodes)
    proper = f"v{file.version}" if anime and file is not None else "Proper"
    values |= quality_values(file, proper) | file_values(file)
    values |= media_values(file, names_vvc=True)
    cleaning = cleaning_of(naming)
    values |= _episode_title_values(template, values, episodes, cleaning)
    return render_segment(template, values, cleaning).replace(_ELLIPSIS, "...")


_SAMPLE_TITLE = "The Séries: Part 2?"
_SAMPLE_YEAR = 2010
_SAMPLE_SUFFIX = ".mkv"


def _sample_record(key: str, shape: InterpretationShape | None, season: int) -> TvRecord:
    target = LibraryTarget("naming-sample", key)
    return TvRecord(
        target,
        _SAMPLE_TITLE,
        (),
        tuple(
            EpisodeRecord(
                MediaItem(target, f"e{number}"),
                season,
                number,
                absolute_numbers=(number,),
                air_date=date(2013, 10, 29 + number - 1),
                title=f"Episode Title ({number})",
            )
            for number in (1, 2, 3)
        ),
        preferred_shape=shape,
        tvdb_id=12345,
        tmdb_id=67890,
        imdb_id="tt7654321",
        year=_SAMPLE_YEAR,
    )


#: The file every example is named for, so a preview shows the file tokens.
_SAMPLE_FILE = FileFacts(
    "WEBDL-1080p",
    version=2,
    release_title="The.Series.Part.2.S01E01.PROPER.1080p.WEB-DL.DDP5.1.H.264-RlsGrp",
    release_group="RlsGrp",
    custom_formats=("x264",),
    media=SAMPLE_MEDIA,
)


#: Each example, the sample it renders, how many episodes it covers, and the
#: setting it exercises — so a sample that fails to render names the
#: template to fix.
_SAMPLES: tuple[tuple[str, TvRecord, int, str], ...] = (
    ("episode", _sample_record("standard", None, 1), 1, STANDARD_EPISODE),
    ("multi_episode", _sample_record("standard", None, 1), 3, STANDARD_EPISODE),
    (
        "daily_episode",
        _sample_record("daily", InterpretationShape.DATED_EPISODE, 2013),
        1,
        DAILY_EPISODE,
    ),
    (
        "anime_episode",
        _sample_record("anime", InterpretationShape.ABSOLUTE_EPISODE, 1),
        1,
        ANIME_EPISODE,
    ),
    (
        "anime_multi_episode",
        _sample_record("anime", InterpretationShape.ABSOLUTE_EPISODE, 1),
        2,
        ANIME_EPISODE,
    ),
    ("special_episode", _sample_record("specials", None, SPECIALS_SEASON), 1, SPECIALS_FOLDER),
)


class TvNaming:
    """The TV module's naming scheme: upstream's series folders, formats and styles.

    Tokens follow upstream's series names and meanings where Solarr holds the data.
    Episode titles and the series year come from the record's metadata; quality,
    release group and custom formats from the file being imported (ADR-0050
    Decision 9). Media info is not offered: nothing probes a file.
    """

    fields: tuple[NamingField, ...] = (
        NamingField(
            SERIES_FOLDER, "folder", "{Series Title}{ (Series Year)}", _SERIES_FOLDER_TOKENS
        ),
        NamingField(SEASON_FOLDER, "folder", "Season {season:00}", _SEASON_FOLDER_TOKENS),
        NamingField(SPECIALS_FOLDER, "folder", "Season {season:00}", _SEASON_FOLDER_TOKENS),
        NamingField(STANDARD_EPISODE, "file", _DEFAULT_EPISODE, _EPISODE_TOKENS),
        NamingField(DAILY_EPISODE, "file", _DEFAULT_EPISODE, _EPISODE_TOKENS),
        NamingField(ANIME_EPISODE, "file", _DEFAULT_EPISODE, _EPISODE_TOKENS),
        NamingField(MULTI_EPISODE_STYLE, "choice", "repeat", choices=MULTI_EPISODE_STYLES),
        *CLEANING_FIELDS,
    )

    def problems(self, values: Mapping[str, str]) -> dict[str, str]:
        used, problems = check_fields(self.fields, values)
        tokens = {key: frozenset(names) for key, names in used.items()}
        requirements: dict[str, tuple[Callable[[frozenset[str]], bool], str]] = {
            SERIES_FOLDER: (
                lambda names: bool(_TITLE_KEYS & names),
                "must contain the series title",
            ),
            SEASON_FOLDER: (lambda names: "season" in names, "must contain the season number"),
            STANDARD_EPISODE: (
                lambda names: _NUMBERED <= names,
                "must contain the season and episode numbers",
            ),
            DAILY_EPISODE: (
                lambda names: _NUMBERED <= names or "airdate" in names,
                "must contain the air date, or the season and episode numbers",
            ),
            ANIME_EPISODE: (
                lambda names: _NUMBERED <= names or "absolute" in names,
                "must contain the absolute number, or the season and episode numbers",
            ),
        }
        for key, (satisfied, message) in requirements.items():
            if key in tokens and not satisfied(tokens[key]):
                problems[key] = message
        if problems:
            return problems
        try:
            self.folder_name(values, _SAMPLE_TITLE, _SAMPLE_YEAR, {})
        except ValueError as error:
            problems[SERIES_FOLDER] = str(error)
        for _key, record, count, field in _SAMPLES:
            try:
                self._example(values, record, count)
            except ValueError as error:
                problems.setdefault(field, str(error))
        return problems

    def examples(self, values: Mapping[str, str]) -> tuple[NamingExample, ...]:
        folder = self.folder_name(
            values, _SAMPLE_TITLE, _SAMPLE_YEAR, _record_identifiers(_SAMPLES[0][1])
        )
        examples = [NamingExample("series_folder", folder)]
        for key, record, count, _field in _SAMPLES:
            examples.append(NamingExample(key, self._example(values, record, count)))
        return tuple(examples)

    def _example(self, values: Mapping[str, str], record: TvRecord, count: int) -> str:
        # The series folder comes from the add-time rendering (with the
        # metadata year), the rest from the module's own import layout — the
        # same two steps an added series and its first import take.
        folder = self.folder_name(values, record.title, _SAMPLE_YEAR, _record_identifiers(record))
        module = TvModule(record.target.owner, (record,), values)
        layout = module.import_layout(
            tuple(episode.item for episode in record.episodes[:count]), _SAMPLE_FILE
        )
        return str(PurePosixPath(folder, *layout.parts[1:-1], layout.parts[-1] + _SAMPLE_SUFFIX))

    def metadata_folder(self, values: Mapping[str, str], metadata: MetadataResult) -> str:
        return self.folder_name(
            values, metadata.title, metadata.year, metadata_identifiers(metadata)
        )

    def folder_name(
        self,
        values: Mapping[str, str],
        title: str,
        year: int | None,
        identifiers: Mapping[str, str],
    ) -> str:
        tokens = _series_values(title, identifiers) | _year_values(title, year)
        return render_segment(values[SERIES_FOLDER], tokens, cleaning_of(values))


NAMING = TvNaming()
