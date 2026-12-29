"""Atomic application commands for adding metadata-backed library targets."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from enum import Enum
from functools import partial

from sqlalchemy import Engine, and_, select, tuple_
from sqlalchemy.orm import Session

from solarr.events import EventBus, TargetAdded, TargetRefreshed
from solarr.host import WriteCoordinator
from solarr.media import (
    AudiobookEdition,
    AudiobookRecord,
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieRecord,
    TitleAlias,
    TvRecord,
    credits_for_role,
    distinct_aliases,
)
from solarr.media.audiobook import audible_identity, parse_audible_identifier
from solarr.media.movie import DEFAULT_MINIMUM_AVAILABILITY, MinimumAvailability
from solarr.media.tv import SPECIALS_SEASON, EpisodeChoice, chosen_episode, with_episodes
from solarr.media.tv_catalog import catalog_numbering, foreign_listing, listing_refusal
from solarr.quality import AUDIOBOOK_DOMAIN, VIDEO_DOMAIN
from solarr.scene_numbering import (
    SceneNumberLookup,
    XemMapping,
    merge_scene_numbers,
    resolve_xem_scene_numbers,
)
from solarr.storage import (
    ItemMonitoring,
    ItemMonitoringStore,
    LibraryStore,
    QualityProfileStore,
    StoredTargetMetadata,
    TargetDetails,
    TargetDetailStore,
    TargetMetadataStore,
)
from solarr.storage.metadata import validate_metadata_result
from solarr.storage.schema import (
    AudiobookEditionRow,
    ItemRow,
    MovieTargetRow,
    RootFolderRow,
    TargetRow,
    TvTargetRow,
)
from solarr.transaction import store_session
from solarr_parser import normalize_title
from solarr_plugin_api import EpisodeMetadata, MetadataIdentifier, MetadataKind, MetadataResult

__all__ = [
    "CatalogFetch",
    "LibraryWriteService",
    "NativeCheck",
    "RefreshOutcome",
    "RefreshRefusedError",
    "RefreshUnavailableError",
    "ResultCheck",
    "episode_monitoring",
    "item_key_from_external_ids",
    "target_key_from_external_ids",
]


class RefreshUnavailableError(RuntimeError):
    """No configured provider could supply the title's metadata again."""


class RefreshRefusedError(RefreshUnavailableError):
    """Every provider answered, but the refresher refused each answer."""


#: Why a provider's answer cannot be merged into the title, or None when it can.
ResultCheck = Callable[[MetadataResult], str | None]

#: Whether an accepted answer is the title's own kind of source, so the lookup
#: may stop there instead of trying the next provider for a better one.
NativeCheck = Callable[[MetadataResult], bool]

#: Reads a title's metadata again: the kind, the identifiers it is known by
#: (most preferred first), the provider instance that supplied it last, a check
#: each answer must pass (a refused answer passes the lookup on to the next
#: provider) and whether an accepted answer is native (a non-native one is kept
#: while the remaining providers are asked for a native one). Answers the
#: instance that answered and its result.
CatalogFetch = Callable[
    [MetadataKind, Sequence[MetadataIdentifier], str | None, ResultCheck, NativeCheck],
    tuple[str, MetadataResult],
]


@dataclass(frozen=True, slots=True)
class RefreshOutcome:
    """What one catalog refresh changed (ADR-0056)."""

    target: LibraryTarget
    title: str
    #: Items the provider lists that the catalog did not have.
    added: int
    #: Items the catalog keeps although the provider no longer lists them.
    retained: int


def _external_key(prefix: str, identifiers: Sequence[MetadataIdentifier]) -> str:
    """Encode external ids reversibly, so distinct tuples cannot collide.

    Sorting makes provider ordering irrelevant. Canonical JSON preserves every
    namespace/value boundary, and URL-safe base64 is a one-to-one encoding of
    those bytes; unlike a truncated digest, the result has no collision case.
    """

    values = sorted((identifier.namespace, identifier.value) for identifier in identifiers)
    if not values or len(values) != len(set(values)):
        raise ValueError("external identifiers must be non-empty and unique")
    raw = json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode()
    encoded = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    return f"{prefix}:v1:{encoded}"


def _external_ids_of(key: str) -> frozenset[tuple[str, str]]:
    """The ids ``_external_key`` built a key from; none for a key of another origin."""

    _, marker, encoded = key.partition(":v1:")
    if not marker:
        return frozenset()
    try:
        raw = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        return frozenset((str(namespace), str(value)) for namespace, value in json.loads(raw))
    except (TypeError, ValueError):
        return frozenset()


#: Where a title's record states an external id. An owner holds one kind of
#: title, so its own rows are the only ones a column can answer for.
_ID_COLUMNS = {
    "imdb": (MovieTargetRow.imdb_id, TvTargetRow.imdb_id),
    "tmdb": (MovieTargetRow.tmdb_id, TvTargetRow.tmdb_id),
    "tvdb": (TvTargetRow.tvdb_id,),
}


def canonical_identifier(identifier: MetadataIdentifier) -> tuple[str, str]:
    """The one spelling of an external id, for comparing titles by their ids."""

    if identifier.namespace == "audible":
        region, asin = parse_audible_identifier(identifier.value)
        if asin is not None:
            return identifier.namespace, asin if region is None else f"{region}:{asin}"
    return identifier.namespace, identifier.value


def held_identifiers(session: Session, owner: str) -> dict[LibraryTarget, set[tuple[str, str]]]:
    """Every id each title of one owner states outside its stored metadata.

    Its columns, the ids its key was built from and each edition's Audible id,
    each as :func:`canonical_identifier` spells it. A title stating none is
    listed with none.
    """

    found: dict[str, set[tuple[str, str]]] = {
        key: {canonical_identifier(MetadataIdentifier(*one)) for one in _external_ids_of(key)}
        for key in session.scalars(
            select(TargetRow.target_key).where(TargetRow.owner == owner).order_by(TargetRow.id)
        )
    }
    for namespace, columns in _ID_COLUMNS.items():
        for column in columns:
            row = column.class_
            for key, value in session.execute(
                select(TargetRow.target_key, column)
                .join(row, row.target_id == TargetRow.id)
                .where(TargetRow.owner == owner, column.is_not(None))
            ):
                found.setdefault(key, set()).add((namespace, str(value)))
    for key, region, asin in session.execute(
        select(
            TargetRow.target_key,
            AudiobookEditionRow.audible_region,
            AudiobookEditionRow.audible_asin,
        )
        .join(ItemRow, ItemRow.target_id == TargetRow.id)
        .join(AudiobookEditionRow, AudiobookEditionRow.item_id == ItemRow.id)
        .where(TargetRow.owner == owner, AudiobookEditionRow.audible_asin.is_not(None))
    ):
        value = f"{asin}" if region is None else f"{region}:{asin}"
        found.setdefault(key, set()).add(canonical_identifier(MetadataIdentifier("audible", value)))
    return {LibraryTarget(owner, key): ids for key, ids in found.items()}


def target_key_from_external_ids(result: MetadataResult) -> str:
    return _external_key(result.kind.value, result.identifiers)


def item_key_from_external_ids(identifiers: Sequence[MetadataIdentifier]) -> str:
    return _external_key("item", identifiers)


def _accept_any(_result: MetadataResult) -> str | None:
    return None


def _always_native(_result: MetadataResult) -> bool:
    return True


def _namespace_ids(result: MetadataResult) -> dict[str, str]:
    values: dict[str, str] = {}
    for identifier in result.identifiers:
        existing = values.setdefault(identifier.namespace.casefold(), identifier.value)
        if existing != identifier.value:
            raise ValueError(f"metadata has conflicting {identifier.namespace!r} identifiers")
    return values


def _numeric_id(values: Mapping[str, str], namespace: str) -> int | None:
    raw = values.get(namespace)
    if raw is None:
        return None
    try:
        value = int(raw)
    except ValueError as error:
        raise ValueError(f"metadata {namespace} identifier must be an integer") from error
    if value < 1 or str(value) != raw:
        raise ValueError(f"metadata {namespace} identifier must be a canonical positive integer")
    return value


def _item_states(
    target: LibraryTarget,
    item_keys: tuple[str, ...],
    requested: bool | Mapping[str, bool],
) -> tuple[ItemMonitoring, ...]:
    if isinstance(requested, bool):
        return tuple(ItemMonitoring(target, key, requested) for key in item_keys)
    if set(requested) != set(item_keys):
        raise ValueError("item monitoring keys must exactly match the metadata item catalog")
    return tuple(ItemMonitoring(target, key, requested[key]) for key in item_keys)


def episode_monitoring(
    choice: EpisodeChoice, result: MetadataResult, today: date
) -> dict[str, bool]:
    """Each new episode's flag under an add-time choice, by item key."""

    seasons = {episode.season for episode in result.episodes}
    return {
        item_key_from_external_ids((episode.identifier,)): chosen_episode(
            choice,
            episode.season,
            episode.number,
            episode.air_date,
            seasons=seasons,
            today=today,
        )
        for episode in result.episodes
    }


#: Stable item key for an audiobook target's primary edition slot.
DEFAULT_AUDIOBOOK_EDITION_KEY = "default"


def _binding_aliases(result: MetadataResult) -> tuple[str, ...]:
    """Return only aliases that add a distinct, indexable binding."""

    return distinct_aliases(result.title, (title.title for title in result.alternate_titles))


def _series_title_aliases(result: MetadataResult) -> tuple[TitleAlias, ...]:
    """Keep distinct provider titles, prioritizing the original-language name."""

    candidates = (result.original_title, *(title.title for title in result.alternate_titles))
    return tuple(TitleAlias(title) for title in distinct_aliases(result.title, candidates))


def _extract_audible_identity(result: MetadataResult) -> tuple[str | None, str | None]:
    _namespace_ids(result)
    return audible_identity(result)


def _default_audiobook_edition(record: AudiobookRecord) -> AudiobookEdition:
    return next(edition for edition in record.editions if edition.is_default)


def _audiobook_identity_refusal(record: AudiobookRecord, result: MetadataResult) -> str | None:
    default = _default_audiobook_edition(record)
    expected_region = default.audible_region.strip().casefold() if default.audible_region else None
    raw_expected_asin = default.audible_asin if default.audible_asin is not None else record.asin
    expected_asin = raw_expected_asin.strip().upper() if raw_expected_asin else None
    if expected_region is None and expected_asin is None:
        return None
    got_region, got_asin = _extract_audible_identity(result)
    if (got_region, got_asin) != (expected_region, expected_asin):
        return (
            f"returned audible identity {got_region}:{got_asin} "
            f"instead of {expected_region}:{expected_asin}"
        )
    return None


def _audible_held(
    session: Session,
    owner: str,
    identifiers: Collection[MetadataIdentifier],
) -> dict[MetadataIdentifier, LibraryTarget]:
    found: dict[MetadataIdentifier, LibraryTarget] = {}
    asked: dict[tuple[str | None, str], list[MetadataIdentifier]] = {}
    for identifier in identifiers:
        if identifier.namespace != "audible":
            continue
        region, asin = parse_audible_identifier(identifier.value)
        if asin is not None:
            asked.setdefault((region, asin), []).append(identifier)
    if not asked:
        return found
    regional_pairs = [(region, asin) for region, asin in asked if region is not None]
    bare_asins = [asin for region, asin in asked if region is None]
    if regional_pairs:
        for key, region, asin in session.execute(
            select(
                TargetRow.target_key,
                AudiobookEditionRow.audible_region,
                AudiobookEditionRow.audible_asin,
            )
            .join(ItemRow, ItemRow.target_id == TargetRow.id)
            .join(AudiobookEditionRow, AudiobookEditionRow.item_id == ItemRow.id)
            .where(
                TargetRow.owner == owner,
                tuple_(
                    AudiobookEditionRow.audible_region,
                    AudiobookEditionRow.audible_asin,
                ).in_(regional_pairs),
            )
            .order_by(TargetRow.id, AudiobookEditionRow.is_default.desc())
        ):
            for identifier in asked.get((region, asin), ()):
                found.setdefault(identifier, LibraryTarget(owner, key))
    if bare_asins:
        for key, asin in session.execute(
            select(TargetRow.target_key, AudiobookEditionRow.audible_asin)
            .join(ItemRow, ItemRow.target_id == TargetRow.id)
            .join(AudiobookEditionRow, AudiobookEditionRow.item_id == ItemRow.id)
            .where(
                and_(
                    TargetRow.owner == owner,
                    AudiobookEditionRow.audible_region.is_(None),
                    AudiobookEditionRow.audible_asin.in_(bare_asins),
                )
            )
            .order_by(TargetRow.id, AudiobookEditionRow.is_default.desc())
        ):
            for identifier in asked.get((None, asin), ()):
                found.setdefault(identifier, LibraryTarget(owner, key))
    return found


class Unset(Enum):
    """An argument the caller left out, where ``None`` is a value of its own."""

    UNSET = "unset"


class LibraryWriteService:
    """Build and commit one complete library aggregate as one SQLite write."""

    def __init__(
        self,
        engine: Engine,
        writes: WriteCoordinator,
        events: EventBus | None = None,
        *,
        scene_numbers: SceneNumberLookup | None = None,
    ) -> None:
        self._engine = engine
        self._writes = writes
        self._library = LibraryStore(engine=engine)
        self._details = TargetDetailStore(engine)
        self._monitoring = ItemMonitoringStore(engine)
        self._profiles = QualityProfileStore(engine)
        self._metadata = TargetMetadataStore(engine)
        self._events = events
        self._scene_numbers = scene_numbers

    def held(
        self, owner: str, identifiers: Collection[MetadataIdentifier]
    ) -> dict[MetadataIdentifier, LibraryTarget]:
        """The title this owner already has under each external id.

        An id with a column is looked up there, which also finds a title
        imported from an upstream host. Any other, such as TVmaze's, is read
        from the keys native adds build out of a title's ids.
        """

        held: dict[MetadataIdentifier, LibraryTarget] = {}
        with store_session(self._engine) as session:
            for namespace, columns in _ID_COLUMNS.items():
                asked = {one.value: one for one in identifiers if one.namespace == namespace}
                # One read per column, whatever the number of results.
                for column in columns if asked else ():
                    row = column.class_
                    for key, value in session.execute(
                        select(TargetRow.target_key, column)
                        .join(row, row.target_id == TargetRow.id)
                        .where(TargetRow.owner == owner, column.in_(asked))
                        .order_by(TargetRow.id)
                    ):
                        identifier = asked.get(str(value))
                        if identifier is not None:
                            held.setdefault(identifier, LibraryTarget(owner, key))
            held.update(_audible_held(session, owner, identifiers))
            unread = [
                one
                for one in identifiers
                if one.namespace not in _ID_COLUMNS and one.namespace != "audible"
            ]
            if unread:
                for key in session.scalars(
                    select(TargetRow.target_key)
                    .where(TargetRow.owner == owner)
                    .order_by(TargetRow.id)
                ):
                    ids = _external_ids_of(key)
                    for identifier in unread:
                        if (identifier.namespace, identifier.value) in ids:
                            held.setdefault(identifier, LibraryTarget(owner, key))
        return held

    def add_movie(
        self,
        result: MetadataResult,
        *,
        owner: str,
        provider_instance_key: str,
        refreshed: datetime,
        root_folder_key: str,
        profile_key: str,
        path: str,
        monitored: bool = True,
        item_monitoring: bool | Mapping[str, bool] = True,
        minimum_availability: MinimumAvailability | None = None,
    ) -> MovieRecord:
        validate_metadata_result(result)
        if result.kind is not MetadataKind.MOVIE:
            raise ValueError("movie add requires movie metadata")
        target = LibraryTarget(owner, target_key_from_external_ids(result))
        identifiers = _namespace_ids(result)
        item_key = item_key_from_external_ids(result.identifiers)
        record = MovieRecord(
            target,
            result.title,
            _binding_aliases(result),
            result.year,
            (MovieEdition(MediaItem(target, item_key), is_default=True),),
            tmdb_id=_numeric_id(identifiers, "tmdb"),
            imdb_id=identifiers.get("imdb"),
            minimum_availability=minimum_availability or DEFAULT_MINIMUM_AVAILABILITY,
        )
        self._commit(
            record,
            result,
            provider_instance_key,
            refreshed,
            root_folder_key,
            profile_key,
            path,
            monitored,
            _item_states(target, (item_key,), item_monitoring),
            self._library._add_movie,
            expected_domain=VIDEO_DOMAIN,
        )
        if self._events is not None:
            self._events.publish(TargetAdded(record))
        return record

    def add_series(
        self,
        result: MetadataResult,
        *,
        owner: str,
        provider_instance_key: str,
        refreshed: datetime,
        root_folder_key: str,
        profile_key: str,
        path: str,
        monitored: bool = True,
        item_monitoring: bool | Mapping[str, bool] = True,
        monitor_new_items: bool = True,
        scene_mappings: tuple[XemMapping, ...] | None | Unset = Unset.UNSET,
    ) -> TvRecord:
        """Add a series, asking TheXEM for its scene numbers unless they are given."""

        validate_metadata_result(result)
        if result.kind is not MetadataKind.SERIES:
            raise ValueError("series add requires series metadata")
        if not result.episodes:
            raise ValueError("series metadata requires a complete non-empty episode catalog")
        target = LibraryTarget(owner, target_key_from_external_ids(result))
        identifiers = _namespace_ids(result)
        episodes = tuple(self._episode(target, episode) for episode in result.episodes)
        record = TvRecord(
            target,
            result.title,
            _series_title_aliases(result),
            episodes,
            tvdb_id=_numeric_id(identifiers, "tvdb"),
            tmdb_id=_numeric_id(identifiers, "tmdb"),
            imdb_id=identifiers.get("imdb"),
            original_country=result.original_country,
            year=result.year,
            # A new series has had no title removed; TheXEM fills scene
            # numbering below when the catalog is TVDB-numbered (ADR-0080).
            removed_aliases=(),
            scene_numbers=(),
        )
        if record.tvdb_id is not None and catalog_numbering(record) == "tvdb":
            xem_mappings = (
                self._fetch_scene_mappings(record.tvdb_id)
                if scene_mappings is Unset.UNSET
                else scene_mappings
            )
            if xem_mappings:
                record = replace(
                    record,
                    scene_numbers=resolve_xem_scene_numbers(record.episodes, xem_mappings),
                )
        item_keys = tuple(episode.item.key for episode in episodes)
        self._commit(
            record,
            result,
            provider_instance_key,
            refreshed,
            root_folder_key,
            profile_key,
            path,
            monitored,
            _item_states(target, item_keys, item_monitoring),
            self._library._add_tv,
            expected_domain=VIDEO_DOMAIN,
            monitor_new_items=monitor_new_items,
        )
        if self._events is not None:
            self._events.publish(TargetAdded(record))
        return record

    def prepare_series(self, result: MetadataResult) -> partial[TvRecord]:
        """``add_series`` with TheXEM already asked, so the add needs no network."""

        # Only a TVDB-numbered catalog takes scene numbers.
        tvdb_id = (
            _numeric_id(_namespace_ids(result), "tvdb")
            if any(episode.identifier.namespace == "tvdb" for episode in result.episodes)
            else None
        )
        mappings = None if tvdb_id is None else self._fetch_scene_mappings(tvdb_id)
        return partial(self.add_series, scene_mappings=mappings)

    def _fetch_scene_mappings(self, tvdb_id: int) -> tuple[XemMapping, ...] | None:
        if self._scene_numbers is None:
            return None
        return self._scene_numbers.fetch_mappings(tvdb_id)

    def add_audiobook(
        self,
        result: MetadataResult,
        *,
        owner: str,
        provider_instance_key: str,
        refreshed: datetime,
        root_folder_key: str,
        profile_key: str,
        path: str,
        monitored: bool = True,
        item_monitoring: bool | Mapping[str, bool] = True,
    ) -> AudiobookRecord:
        validate_metadata_result(result)
        if result.kind is not MetadataKind.AUDIOBOOK:
            raise ValueError("audiobook add requires audiobook metadata")
        target = LibraryTarget(owner, target_key_from_external_ids(result))
        authors = credits_for_role(result, "author")
        narrators = credits_for_role(result, "narrator")
        audible_region, audible_asin = _extract_audible_identity(result)
        series = "" if result.collection is None else result.collection.title
        series_position = "" if result.collection is None else result.collection.position
        default_edition = AudiobookEdition(
            MediaItem(target, DEFAULT_AUDIOBOOK_EDITION_KEY),
            is_default=True,
            language=result.original_language,
            abridged=result.abridged,
            # 0 is how a provider says it does not know.
            runtime_minutes=result.runtime_minutes or None,
            release_date=result.release_date,
            audible_asin=audible_asin,
            audible_region=audible_region,
            narrators=narrators,
        )
        record = AudiobookRecord(
            target,
            result.title,
            _binding_aliases(result),
            result.year,
            (default_edition,),
            author=", ".join(authors),
            authors=authors,
            narrator=", ".join(narrators),
            series=series,
            series_position=series_position,
            asin=audible_asin,
            abridged=result.abridged,
            release_date=result.release_date,
        )
        self._commit(
            record,
            result,
            provider_instance_key,
            refreshed,
            root_folder_key,
            profile_key,
            path,
            monitored,
            _item_states(target, (DEFAULT_AUDIOBOOK_EDITION_KEY,), item_monitoring),
            self._library._add_audiobook,
            expected_domain=AUDIOBOOK_DOMAIN,
        )
        if self._events is not None:
            self._events.publish(TargetAdded(record))
        return record

    def refresh_movie(
        self, target: LibraryTarget, fetch: CatalogFetch, refreshed: datetime
    ) -> RefreshOutcome:
        """Read a movie's metadata again; its identity and editions stay as they are.

        Title, year, aliases and external ids follow the provider, as upstream's
        ``RefreshMovieService`` updates them. The target and item keys never
        change: they are the identity files, history and compat ids hang on.
        The provider is asked outside the write lock; the record is read again
        and merged under it, so an edit committed meanwhile is not undone.
        """

        held = self._library.movie_record(target)
        stored = self._metadata.get(target)
        provider, result = fetch(
            MetadataKind.MOVIE,
            _lookup_identifiers(
                stored.result.identifiers if stored is not None else (),
                (("tmdb", held.tmdb_id), ("imdb", held.imdb_id)),
            ),
            None if stored is None else stored.provider_instance_key,
            _accept_any,
            _always_native,
        )
        validate_metadata_result(result)
        if result.kind is not MetadataKind.MOVIE:
            raise ValueError("movie refresh requires movie metadata")
        identifiers = _namespace_ids(result)
        metadata = StoredTargetMetadata(target, result, provider, refreshed)
        changed = False
        title = held.title

        def run() -> None:
            nonlocal changed, title
            record = self._library.movie_record(target)
            updated = replace(
                record,
                title=result.title,
                # The old title stays an alias: releases already posted under
                # it must still match.
                aliases=distinct_aliases(
                    result.title, (*_binding_aliases(result), *record.aliases, record.title)
                ),
                year=result.year if result.year is not None else record.year,
                tmdb_id=_numeric_id(identifiers, "tmdb") or record.tmdb_id,
                imdb_id=identifiers.get("imdb") or record.imdb_id,
            )
            changed, title = updated != record, updated.title
            with store_session(self._engine) as session, session.begin():
                if changed:
                    self._library._replace_movie(session, updated)
                self._metadata._record(session, self._keeping_language(metadata))

        self._writes.run(run)
        if changed and self._events is not None:
            self._events.publish(TargetRefreshed(target))
        return RefreshOutcome(target, title, 0, 0)

    def refresh_series(
        self, target: LibraryTarget, fetch: CatalogFetch, refreshed: datetime
    ) -> RefreshOutcome:
        """Read a series' episode catalog again and add what is new (ADR-0056).

        A listing in another numbering than the catalog's is merged only where
        it demonstrably agrees with the held episodes (``listing_refusal``),
        and without its specials; a disagreeing one is passed over for the next
        provider, and a provider numbering the catalog's own way is preferred
        when one is enabled. The provider is asked outside the write
        lock; the record, its flags and
        ``monitorNewItems`` are read again and merged under it, so an edit or
        import committed meanwhile is not undone. See ``_merge_series``.
        """

        held = self._library.tv_record(target)
        # A catalog mixing numberings is refused before any provider is asked.
        catalog_numbering(held)
        stored = self._metadata.get(target)
        provider, result = fetch(
            MetadataKind.SERIES,
            _lookup_identifiers(
                stored.result.identifiers if stored is not None else (),
                (("tvdb", held.tvdb_id), ("tmdb", held.tmdb_id), ("imdb", held.imdb_id)),
            ),
            None if stored is None else stored.provider_instance_key,
            lambda answer: listing_refusal(held, answer),
            lambda answer: not foreign_listing(held, answer),
        )
        validate_metadata_result(result)
        if result.kind is not MetadataKind.SERIES:
            raise ValueError("series refresh requires series metadata")
        if not result.episodes:
            raise ValueError("series metadata requires a complete non-empty episode catalog")
        # Fetch TheXEM mappings outside the write lock when the catalog uses
        # TVDB numbering (ADR-0080); an outage returns None and leaves held
        # scene numbers untouched.
        refreshed_tvdb = _numeric_id(_namespace_ids(result), "tvdb") or held.tvdb_id
        xem_mappings = (
            self._scene_numbers.fetch_mappings(refreshed_tvdb)
            if self._scene_numbers is not None
            and refreshed_tvdb is not None
            and catalog_numbering(held) == "tvdb"
            else None
        )
        # A foreign listing's specials are its own numbering's: they are neither
        # merged nor kept to be matched by season and number later.
        metadata = StoredTargetMetadata(
            target,
            _without_specials(result) if foreign_listing(held, result) else result,
            provider,
            refreshed,
        )
        outcome = RefreshOutcome(target, held.title, 0, 0)
        changed = False

        def run() -> None:
            nonlocal outcome, changed
            record = self._library.tv_record(target)
            refusal = listing_refusal(record, result)
            if refusal is not None:
                # An import changed the catalog while the provider was asked.
                raise RefreshRefusedError(f"metadata provider {provider} {refusal}")
            foreign = foreign_listing(record, result)
            flags = {state.item_key: state.monitored for state in self._monitoring.list(target)}
            merged = _merge_series(
                record,
                _without_specials(result) if foreign else result,
                flags,
                self._details.monitor_new_items(target),
                listed_specials=not foreign,
            )
            updated, states, retained = merged
            if (
                xem_mappings is not None
                and updated.tvdb_id == refreshed_tvdb
                and catalog_numbering(updated) == "tvdb"
            ):
                fetched_scene = resolve_xem_scene_numbers(updated.episodes, xem_mappings)
                updated = replace(
                    updated,
                    scene_numbers=merge_scene_numbers(
                        record.scene_numbers or (), fetched_scene, episodes=updated.episodes
                    ),
                )
            changed = updated != record or bool(states)
            outcome = RefreshOutcome(target, updated.title, len(states), retained)
            with store_session(self._engine) as session, session.begin():
                if changed:
                    self._library._replace_tv(session, updated)
                for state in states:
                    self._monitoring._record(session, state)
                self._metadata._record(session, self._keeping_language(metadata))

        self._writes.run(run)
        if changed and self._events is not None:
            self._events.publish(TargetRefreshed(target))
        return outcome

    def refresh_audiobook(
        self, target: LibraryTarget, fetch: CatalogFetch, refreshed: datetime
    ) -> RefreshOutcome:
        """Read an audiobook recording again while keeping secondary editions intact.

        Refuses any answer whose Audible ``(region, asin)`` disagrees with the
        target's default edition, preserving recording-per-target identity
        (ADR-0089).
        """

        held = self._library.audiobook_record(target)
        held_default = _default_audiobook_edition(held)
        stored = self._metadata.get(target)
        primary_asin = held_default.audible_asin or held.asin
        primary_audible = (
            f"{held_default.audible_region}:{primary_asin}"
            if primary_asin is not None and held_default.audible_region
            else primary_asin
        )
        provider, result = fetch(
            MetadataKind.AUDIOBOOK,
            _lookup_identifiers(
                stored.result.identifiers if stored is not None else (),
                (("audible", primary_audible),),
            ),
            None if stored is None else stored.provider_instance_key,
            lambda answer: _audiobook_identity_refusal(held, answer),
            _always_native,
        )
        validate_metadata_result(result)
        if result.kind is not MetadataKind.AUDIOBOOK:
            raise ValueError("audiobook refresh requires audiobook metadata")
        metadata = StoredTargetMetadata(target, result, provider, refreshed)
        changed = False
        title = held.title

        def run() -> None:
            nonlocal changed, title
            record = self._library.audiobook_record(target)
            refusal = _audiobook_identity_refusal(record, result)
            if refusal is not None:
                raise RefreshRefusedError(f"metadata provider {provider} {refusal}")
            default = _default_audiobook_edition(record)
            authors = credits_for_role(result, "author")
            narrators = credits_for_role(result, "narrator")
            audible_region, audible_asin = _extract_audible_identity(result)
            updated_default = replace(
                default,
                language=result.original_language or default.language,
                abridged=result.abridged if result.abridged is not None else default.abridged,
                runtime_minutes=result.runtime_minutes or default.runtime_minutes,
                release_date=(
                    result.release_date if result.release_date is not None else default.release_date
                ),
                audible_asin=audible_asin if audible_asin is not None else default.audible_asin,
                audible_region=(
                    audible_region if audible_region is not None else default.audible_region
                ),
                narrators=narrators if narrators else default.narrators,
            )
            updated_editions = tuple(
                updated_default if edition.is_default else edition for edition in record.editions
            )
            updated = replace(
                record,
                title=result.title,
                aliases=_binding_aliases(result),
                year=result.year if result.year is not None else record.year,
                editions=updated_editions,
                author=", ".join(authors) if authors else record.author,
                authors=authors or record.authors,
                narrator=", ".join(updated_default.narrators),
                series=(
                    result.collection.title if result.collection is not None else record.series
                ),
                series_position=(
                    result.collection.position
                    if result.collection is not None
                    else record.series_position
                ),
                asin=updated_default.audible_asin,
                abridged=updated_default.abridged,
                release_date=updated_default.release_date,
            )
            changed, title = updated != record, updated.title
            with store_session(self._engine) as session, session.begin():
                if changed:
                    self._library._replace_audiobook(session, updated)
                self._metadata._record(session, self._keeping_language(metadata))

        self._writes.run(run)
        if changed and self._events is not None:
            self._events.publish(TargetRefreshed(target))
        return RefreshOutcome(target, title, 0, 0)

    def _keeping_language(self, metadata: StoredTargetMetadata) -> StoredTargetMetadata:
        """A refresh whose provider states no original language keeps the held one.

        Unnamed releases are judged by it (ADR-0084), so losing it would refuse
        what the profile accepted before.
        """

        if metadata.result.original_language:
            return metadata
        held = self._metadata.original_language(metadata.target)
        return replace(metadata, result=replace(metadata.result, original_language=held))

    @staticmethod
    def _episode(target: LibraryTarget, value: EpisodeMetadata) -> EpisodeRecord:
        return _episode_record(target, value)

    def _commit[RecordT: MovieRecord | TvRecord | AudiobookRecord](
        self,
        record: RecordT,
        result: MetadataResult,
        provider_instance_key: str,
        refreshed: datetime,
        root_folder_key: str,
        profile_key: str,
        path: str,
        monitored: bool,
        item_states: tuple[ItemMonitoring, ...],
        add_aggregate: Callable[[Session, RecordT], None],
        *,
        expected_domain: str,
        monitor_new_items: bool = True,
    ) -> None:
        target = record.target
        details = TargetDetails(target, path, monitored, datetime.now(UTC), root_folder_key)
        metadata = StoredTargetMetadata(target, result, provider_instance_key, refreshed)

        def run() -> None:
            with store_session(self._engine) as session, session.begin():
                root = session.scalar(
                    select(RootFolderRow).where(RootFolderRow.folder_key == root_folder_key)
                )
                if root is None:
                    raise LookupError(f"unknown root folder: {root_folder_key!r}")
                prefix = root.path.rstrip("/")
                if path != prefix and not path.startswith(f"{prefix}/"):
                    raise ValueError(f"target path {path!r} is outside root folder {root.path!r}")
                self._profiles._require(session, profile_key, expected_domain)
                add_aggregate(session, record)
                self._details._record(session, details)
                if not monitor_new_items:
                    self._details._set_monitor_new_items(session, target, False)
                self._profiles._assign(
                    session, target, profile_key, expected_domain=expected_domain
                )
                for state in item_states:
                    self._monitoring._record(session, state)
                self._metadata._record(session, metadata)

        self._writes.run(run)


def _lookup_identifiers(
    stored: Sequence[MetadataIdentifier], held: Sequence[tuple[str, int | str | None]]
) -> tuple[MetadataIdentifier, ...]:
    """The identifiers to look a title up by, in the module's preferred order.

    The record's own ids come first, in the order given; identifiers only the
    stored metadata knows follow. A title imported without metadata is looked
    up by the ids its record carries.
    """

    found: list[MetadataIdentifier] = []
    for namespace, value in held:
        if value is not None:
            found.append(MetadataIdentifier(namespace, str(value)))
    seen = {(identifier.namespace.casefold(), identifier.value) for identifier in found}
    for identifier in stored:
        if (identifier.namespace.casefold(), identifier.value) not in seen:
            found.append(identifier)
            seen.add((identifier.namespace.casefold(), identifier.value))
    if not found:
        raise ValueError("the title carries no external identifier to look it up by")
    return tuple(found)


def _episode_record(target: LibraryTarget, value: EpisodeMetadata) -> EpisodeRecord:
    return EpisodeRecord(
        MediaItem(target, item_key_from_external_ids((value.identifier,))),
        value.season,
        value.number,
        (() if value.absolute_number is None else (value.absolute_number,)),
        air_date=value.air_date,
        title=value.title,
    )


def _merge_series(
    record: TvRecord,
    result: MetadataResult,
    flags: Mapping[str, bool],
    monitor_new_items: bool,
    *,
    listed_specials: bool = True,
) -> tuple[TvRecord, tuple[ItemMonitoring, ...], int]:
    """The refreshed series, its new items' flags and how many items it kept unlisted.

    As upstream's ``RefreshEpisodeService``, every listed episode takes the
    provider's numbering and air date. It is matched to a held episode first by
    provider identity, across the whole listing, and only then by season and
    number among what is still unmatched (a series imported from upstream keys its
    episodes ``s01e01``); matching identity first keeps a renumbered episode's
    file with it whatever order the provider lists them in. Season and number
    mean the same episode only because the caller merges a listing numbered as
    the catalog is or agrees with it (``listing_refusal``). Unlike upstream, an
    episode the provider no longer lists is kept, with its file, flag and
    history, unless the provider's numbering now names another episode at its
    season and number.

    Absolute numbers must be unique within a season; provider data sometimes
    repeats them (the importer has met this), so the first listed keeps a
    number and later holders lose it. A provider that gives an episode no
    absolute number or air date leaves the held one in place: TVmaze gives no
    absolute numbers, and clearing them broke anime matching. A
    listing without specials (``listed_specials`` false) does not count the
    held specials as unlisted.

    A new episode's flag follows upstream: episode 0 of any season but the first
    is off (``GetMonitoredStatus``); otherwise its season's flag, which for a
    season already held is "any of its episodes is monitored" (how the compat
    season read answers it) and for a new season the series'
    ``monitorNewItems``, season 0 off (``RefreshSeriesService.UpdateSeasons``).
    """

    target = record.target
    listed = [(value, _episode_record(target, value)) for value in result.episodes]
    by_key = {episode.item.key: episode for episode in record.episodes}
    matches: dict[int, EpisodeRecord] = {}
    matched: set[str] = set()
    for index, (_, fresh) in enumerate(listed):
        existing = by_key.get(fresh.item.key)
        if existing is not None and existing.item.key not in matched:
            matches[index] = existing
            matched.add(existing.item.key)
    by_number = {
        (episode.season, episode.number): episode
        for episode in record.episodes
        if episode.item.key not in matched
    }
    for index, (value, fresh) in enumerate(listed):
        if index in matches or fresh.item.key in by_key:
            continue
        existing = by_number.get((value.season, value.number))
        if existing is not None and existing.item.key not in matched:
            matches[index] = existing
            matched.add(existing.item.key)

    episodes: list[EpisodeRecord] = []
    new: list[EpisodeRecord] = []
    numbers: set[tuple[int, int]] = set()
    displaced: set[str] = set()
    for index, (_, fresh) in enumerate(listed):
        existing = matches.get(index)
        if (fresh.season, fresh.number) in numbers:
            # The provider listed one locator twice; the first listing takes
            # it. A held episode listed second keeps its old place below, like
            # an unlisted one, rather than losing its catalog entry.
            if existing is not None:
                displaced.add(existing.item.key)
            continue
        if existing is None:
            if fresh.item.key in by_key:
                continue  # its catalog entry already went to another listing
            episodes.append(fresh)
            new.append(fresh)
        else:
            episodes.append(
                replace(
                    existing,
                    season=fresh.season,
                    number=fresh.number,
                    absolute_numbers=fresh.absolute_numbers or existing.absolute_numbers,
                    air_date=fresh.air_date if fresh.air_date is not None else existing.air_date,
                    title=fresh.title or existing.title,
                )
            )
        numbers.add((fresh.season, fresh.number))
    retained = 0
    for episode in record.episodes:
        listed_elsewhere = episode.item.key in matched and episode.item.key not in displaced
        if listed_elsewhere or (episode.season, episode.number) in numbers:
            continue
        if listed_specials or episode.season != SPECIALS_SEASON:
            retained += 1
        episodes.append(episode)
    episodes = _unique_absolutes(episodes)

    held_seasons: dict[int, bool] = {}
    for episode in record.episodes:
        monitored = flags.get(episode.item.key, True)
        held_seasons[episode.season] = held_seasons.get(episode.season, False) or monitored

    def season_monitored(season: int) -> bool:
        if season in held_seasons:
            return held_seasons[season]
        return season != 0 and monitor_new_items

    states = tuple(
        ItemMonitoring(
            target,
            episode.item.key,
            False
            if episode.number == 0 and episode.season != 1
            else season_monitored(episode.season),
        )
        for episode in new
    )
    identifiers = _namespace_ids(result)
    updated = replace(
        with_episodes(record, tuple(episodes)),
        title=result.title,
        aliases=_refreshed_aliases(record, result),
        tvdb_id=_numeric_id(identifiers, "tvdb") or record.tvdb_id,
        tmdb_id=_numeric_id(identifiers, "tmdb") or record.tmdb_id,
        imdb_id=identifiers.get("imdb") or record.imdb_id,
        # A provider that does not state a country leaves the held one.
        original_country=result.original_country or record.original_country,
        year=result.year if result.year is not None else record.year,
    )
    return updated, states, retained


def _without_specials(result: MetadataResult) -> MetadataResult:
    return replace(
        result,
        episodes=tuple(episode for episode in result.episodes if episode.season != SPECIALS_SEASON),
    )


def _unique_absolutes(episodes: Sequence[EpisodeRecord]) -> list[EpisodeRecord]:
    """Drop absolute numbers a season already gave an earlier episode."""

    seen: set[tuple[int, int]] = set()
    seen_special: set[tuple[int, float]] = set()
    unique: list[EpisodeRecord] = []
    for episode in episodes:
        absolutes = tuple(
            number for number in episode.absolute_numbers if (episode.season, number) not in seen
        )
        specials = tuple(
            number
            for number in episode.special_absolute_numbers
            if (episode.season, number) not in seen_special
        )
        seen.update((episode.season, number) for number in absolutes)
        seen_special.update((episode.season, number) for number in specials)
        unique.append(
            episode
            if absolutes == episode.absolute_numbers
            and specials == episode.special_absolute_numbers
            else replace(episode, absolute_numbers=absolutes, special_absolute_numbers=specials)
        )
    return unique


def _refreshed_aliases(record: TvRecord, result: MetadataResult) -> tuple[TitleAlias, ...]:
    """Provider aliases first, then the old title and held aliases, one per binding.

    The module binds titles by their normalized form whatever the alias's
    season, so two spellings that normalize alike (a retitle that only drops a
    colon) are one binding: keeping both would make the record invalid and
    every later refresh fail.

    A provider's titles carry no season, so a held alias that names one
    (entered by a person or imported) keeps it when the provider lists the
    same title, and one held for several seasons keeps them all. A provider title or old title
    a person removed in the alias editor is not
    added back.
    """

    seen = {normalize_title(result.title)}
    removed = {normalize_title(alias.title) for alias in record.removed_aliases or ()}
    scoped: dict[str, list[TitleAlias]] = {}
    for alias in record.aliases:
        if alias.season is not None:
            scoped.setdefault(normalize_title(alias.title), []).append(alias)
    aliases: list[TitleAlias] = []
    # The old title stays an alias: releases already posted under it must
    # still match.
    offered = tuple(
        alias
        for alias in (*_series_title_aliases(result), TitleAlias(record.title))
        if normalize_title(alias.title) not in removed
    )
    for alias in (*offered, *record.aliases):
        key = normalize_title(alias.title)
        if not key or key in seen:
            continue
        seen.add(key)
        aliases.extend(scoped.get(key, (alias,)))
    return tuple(aliases)
