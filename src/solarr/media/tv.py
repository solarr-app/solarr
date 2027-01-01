"""Pure in-memory TV target and episode claim module."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from datetime import date
from pathlib import PurePosixPath

from solarr_parser import InterpretationShape, TitleContext, normalize_title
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
from ._naming import FileFacts, resolve_values
from ._tv_matching import (
    DEFAULT_SHAPE_ORDER,
    build_search_queries,
    check_claim_refusal,
    check_import_refusal,
    check_restates_grab,
    is_pack,
    resolve_items,
    stated_shape,
    within_season_scope,
)
from ._tv_naming import (
    ANIME_EPISODE,
    DAILY_EPISODE,
    MULTI_EPISODE_STYLE,
    MULTI_EPISODE_STYLES,
    NAMING,
    SEASON_FOLDER,
    SERIES_FOLDER,
    SPECIALS_FOLDER,
    STANDARD_EPISODE,
    TvNaming,
    render_episode_layout,
)
from ._tv_numbering import SeriesNumbering, numbering_of, shape_of, suggested_numbering
from ._tv_records import (
    EXTERNAL_KIND,
    GROUP_KIND,
    PRESENTATION_KIND,
    SPECIALS_GROUP_KIND,
    SPECIALS_SEASON,
    WHOLE_SERIES,
    EpisodeChoice,
    EpisodeRecord,
    SceneNumber,
    SceneNumberSource,
    TitleAlias,
    TitleFacts,
    TvRecord,
    TvState,
    build_state,
    chosen_episode,
    episodes_by_number,
    in_scope,
    record_identifiers,
    season_group,
    title_facts,
    with_edited_aliases,
    with_episodes,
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
from .numbering import Numbering
from .presentation import (
    ItemDescription,
    ItemGroup,
    ItemPresentation,
    TargetFacts,
    TargetPresentation,
    sort_key,
    unreleased,
)
from .reader import DEFAULT_VIDEO_READER, ReleaseReader, ReleaseReading, video_detail
from .requesting import RequestablePartItem
from .tv_anime import looks_like_anime

__all__ = [
    "ANIME_EPISODE",
    "DAILY_EPISODE",
    "EXTERNAL_KIND",
    "GROUP_KIND",
    "MULTI_EPISODE_STYLE",
    "MULTI_EPISODE_STYLES",
    "NAMING",
    "PRESENTATION_KIND",
    "SEASON_FOLDER",
    "SERIES_FOLDER",
    "SPECIALS_FOLDER",
    "SPECIALS_GROUP_KIND",
    "SPECIALS_SEASON",
    "STANDARD_EPISODE",
    "EpisodeChoice",
    "EpisodeRecord",
    "SceneNumber",
    "SceneNumberSource",
    "SeriesNumbering",
    "TitleAlias",
    "TvModule",
    "TvNaming",
    "TvRecord",
    "chosen_episode",
    "episodes_by_number",
    "numbering_of",
    "shape_of",
    "suggested_numbering",
    "with_edited_aliases",
    "with_episodes",
]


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
        """``index_titles=False`` defers the title bindings to first matching use."""

        if not owner.strip():
            raise ValueError("module owner must be non-blank")
        self._owner = owner
        self._reader = reader
        self._naming = resolve_values(NAMING.fields, naming)
        self._states: dict[str, TvState] = {}
        for record in records:
            self._states[record.target.key] = build_state(self._owner, record, self._states)
        self._title_facts: dict[str, TitleFacts] | None = None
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
        if self._index is None:
            titles = self._titles()
            self._index = BindingIndex(
                (state.record.target, titles[key].bindings) for key, state in self._states.items()
            )
        return self._index

    def _titles(self) -> dict[str, TitleFacts]:
        if self._title_facts is None:
            records = tuple(state.record for state in self._states.values())
            held_titles = {
                key
                for record in records
                for title in (record.title, *(alias.title for alias in record.aliases))
                if (key := normalize_title(title))
            }
            self._title_facts = {
                record.target.key: title_facts(record, held_titles) for record in records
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
                    for namespace, value in sorted(record_identifiers(state.record).items())
                ),
                tuple(
                    CleanupItem(episode.item.key, (episode.season, episode.number))
                    for episode in state.record.episodes
                ),
            )
            for state in self._states.values()
        )

    def parser_context(self, target: LibraryTarget) -> TitleContext:
        record = self._state(target).record
        return TitleContext(
            record.title,
            aliases=(
                *(alias.title for alias in record.aliases),
                *self._titles()[record.target.key].country_aliases,
            ),
            preferred_shape=record.preferred_shape,
        )

    def sharing_title(self, target: LibraryTarget, title: str) -> tuple[TvRecord, ...]:
        """The other series that bind ``title`` as matching reads it."""

        index = self._bindings()
        holders: dict[LibraryTarget, None] = {}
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

    def item_descriptions(
        self, target: LibraryTarget, metadata: MetadataResult
    ) -> tuple[ItemDescription, ...]:
        """Matched by season and number: a refresh gives every held episode its listing's."""

        listed = episodes_by_number(metadata.episodes)
        told = (
            (held.item.key, listed.get((held.season, held.number)))
            for held in self._state(target).record.episodes
        )
        return tuple(
            ItemDescription(key, one.overview, one.image_url)
            for key, one in told
            if one is not None and (one.overview or one.image_url)
        )

    def request_parts(self, metadata: MetadataResult) -> tuple[ItemGroup, ...] | None:
        seasons = {episode.season for episode in metadata.episodes} - {SPECIALS_SEASON}
        return tuple(season_group(season) for season in sorted(seasons))

    def request_part_items(
        self, metadata: MetadataResult, part_key: str
    ) -> tuple[RequestablePartItem, ...]:
        matching = (
            episode
            for episode in metadata.episodes
            if episode.season != SPECIALS_SEASON and season_group(episode.season).key == part_key
        )
        return tuple(
            RequestablePartItem(
                code=f"S{episode.season:02d}E{episode.number:02d}",
                number=episode.number,
                title=episode.title,
                air_date=episode.air_date,
                runtime_minutes=episode.runtime_minutes,
                overview=episode.overview,
                image_url=episode.image_url,
            )
            for episode in sorted(
                matching,
                key=lambda episode: (
                    episode.number,
                    episode.identifier.namespace,
                    episode.identifier.value,
                ),
            )
        )

    def request_variant(self, metadata: MetadataResult) -> str | None:
        return "anime" if looks_like_anime(metadata) else None

    def requested_items(self, target: LibraryTarget, part: str | None) -> tuple[str, ...]:
        return tuple(
            episode.item.key
            for episode in self._state(target).record.episodes
            if episode.season != SPECIALS_SEASON and season_group(episode.season).key == part
        )

    def request_refusal(
        self, target: LibraryTarget, metadata: MetadataResult, parts: Collection[str]
    ) -> str | None:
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
            runtime_minutes=None if metadata is None else metadata.runtime_minutes,
        )

    def numbering(self, target: LibraryTarget, metadata: MetadataResult | None) -> Numbering:
        current = numbering_of(self._state(target).record.preferred_shape)
        suggested = None if metadata is None else suggested_numbering(metadata)
        return Numbering(
            current,
            tuple(SeriesNumbering),
            None if suggested is current else suggested,
        )

    def presentations(self) -> tuple[TargetPresentation, ...]:
        if self._presentations is None:
            self._presentations = tuple(
                self._presentation(state.record) for state in self._states.values()
            )
        return self._presentations

    def presentation(self, target: LibraryTarget) -> TargetPresentation:
        return self._presentation(self._state(target).record)

    def _presentation(self, record: TvRecord) -> TargetPresentation:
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
                    season_group(episode.season),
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
        stated = {
            interpretation: release_title_keys(interpretation) for interpretation in parsed_view
        }
        binding_index = self._bindings()
        bound_keys = binding_index.keys
        claims: set[MediaClaim] = set()
        for reading, interpretation in pairs:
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
            scoped = in_scope(interpretation.episodes, scopes or (WHOLE_SERIES,))
            if scoped is None:
                continue
            episodes, season_scope = scoped
            items = resolve_items(state, binding_index, interpretation, episodes, season_scope)
            if items and within_season_scope(state, items, season_scope):
                claims.add(MediaClaim(record.target, reading, items))
        return frozenset(claims)

    def select(
        self, target: LibraryTarget, claims: frozenset[MediaClaim]
    ) -> tuple[MediaClaim, ...]:
        preferred = self._state(target).record.preferred_shape

        def rank(claim: MediaClaim) -> tuple[int, int, tuple[str, ...]]:
            shape = stated_shape(claim.interpretation)
            return (
                0 if shape is preferred else 1,
                DEFAULT_SHAPE_ORDER[shape],
                tuple(sorted(item.key for item in claim.items)),
            )

        return tuple(sorted((claim for claim in claims if claim.target == target), key=rank))

    def search_query(self, items: tuple[MediaItem, ...]) -> str:
        return self.search_queries(items)[0].query

    def search_queries(self, items: tuple[MediaItem, ...]) -> tuple[IndexerQuery, ...]:
        record, episodes = self._items_episodes(items)
        return build_search_queries(record, episodes, self.feed_categories)

    def claim_mismatch(self, claim: MediaClaim, requested: frozenset[MediaItem]) -> str | None:
        del requested
        episodes = self._state(claim.target).episodes_by_item
        seasons = {episodes[item].season for item in claim.items}
        if is_pack(claim.interpretation) and seasons == {SPECIALS_SEASON}:
            return "specials are never taken as a season pack"
        return None

    def claim_refusal(
        self, claim: MediaClaim, requested: frozenset[MediaItem], today: date
    ) -> str | None:
        return check_claim_refusal(self._state(claim.target), claim, requested, today)

    def claim_preference(self, claim: MediaClaim) -> tuple[int, ...]:
        count = len(claim.items)
        state = self._state(claim.target)
        anime = state.record.preferred_shape is InterpretationShape.ABSOLUTE_EPISODE
        first = min((state.episodes_by_item[item].number for item in claim.items), default=0)
        return (int(is_pack(claim.interpretation)), count if anime else -count, -first)

    def claim_pack(self, claim: MediaClaim) -> str | None:
        return "episodes" if is_pack(claim.interpretation) else None

    def import_refusal(
        self, requested: frozenset[MediaItem], own: MediaClaim | None, folder: str
    ) -> str | None:
        if not requested:
            episodes = None if own is None else own.interpretation.episodes
            if episodes is not None and episodes.is_full_season:
                return (
                    "single episode file contains all episodes in seasons; "
                    "review the file name or import it manually"
                )
            return None
        state = self._state(next(iter(requested)).target)
        return check_import_refusal(state, requested, own, folder)

    def restates_grab(self, own: MediaClaim, grabbed: ReleaseReading) -> bool:
        return check_restates_grab(own, grabbed)

    def import_layout(
        self, items: tuple[MediaItem, ...], file: FileFacts | None = None
    ) -> PurePosixPath:
        record, episodes = self._items_episodes(items)
        return render_episode_layout(self._naming, record, episodes, file)

    def runtime_minutes(
        self, items: tuple[MediaItem, ...], metadata: MetadataResult | None
    ) -> int | None:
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

    def _state(self, target: LibraryTarget) -> TvState:
        if target.owner != self.owner:
            raise ValueError("target belongs to another module")
        try:
            return self._states[target.key]
        except KeyError as error:
            raise LookupError("this title is not in the library") from error
