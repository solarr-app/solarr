"""Atomic application commands for adding metadata-backed library targets."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import partial

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from solarr.events import EventBus, TargetAdded, TargetRefreshed
from solarr.host import WriteCoordinator
from solarr.library.scene_numbering import (
    SceneNumberLookup,
    XemMapping,
    merge_scene_numbers,
    resolve_xem_scene_numbers,
)
from solarr.media import (
    AudiobookEdition,
    AudiobookRecord,
    EpisodeRecord,
    LibraryTarget,
    MediaItem,
    MovieEdition,
    MovieRecord,
    TvRecord,
    credits_for_role,
    distinct_aliases,
)
from solarr.media.movie import DEFAULT_MINIMUM_AVAILABILITY, MinimumAvailability
from solarr.media.tv import SeriesNumbering, shape_of, suggested_numbering
from solarr.media.tv_catalog import catalog_numbering, foreign_listing, listing_refusal
from solarr.quality.definitions import AUDIOBOOK_DOMAIN, VIDEO_DOMAIN
from solarr.storage.database import LibraryStore
from solarr.storage.details import (
    ItemMonitoring,
    ItemMonitoringStore,
    TargetDetails,
    TargetDetailStore,
)
from solarr.storage.metadata import (
    StoredTargetMetadata,
    TargetMetadataStore,
    validate_metadata_result,
)
from solarr.storage.quality import QualityProfileStore
from solarr.storage.schema import RootFolderRow
from solarr.transaction import store_session
from solarr_plugin_api import EpisodeMetadata, MetadataIdentifier, MetadataKind, MetadataResult

from ._writes_identifiers import (
    DEFAULT_AUDIOBOOK_EDITION_KEY,
    ID_COLUMNS,
    audible_held,
    audiobook_identity_refusal,
    binding_aliases,
    canonical_identifier,
    column_ids,
    default_audiobook_edition,
    episode_monitoring,
    extract_audible_identity,
    held_identifiers,
    item_key_from_external_ids,
    key_ids,
    namespace_ids,
    numeric_id,
    series_title_aliases,
    target_key_from_external_ids,
)
from ._writes_identifiers import item_states as _item_states
from ._writes_refresh import episode_record, lookup_identifiers, merge_series, without_specials

__all__ = [
    "DEFAULT_AUDIOBOOK_EDITION_KEY",
    "CatalogFetch",
    "LibraryWriteService",
    "NativeCheck",
    "RefreshOutcome",
    "RefreshRefusedError",
    "RefreshUnavailableError",
    "ResultCheck",
    "canonical_identifier",
    "episode_monitoring",
    "held_identifiers",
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


def _accept_any(_result: MetadataResult) -> str | None:
    return None


def _always_native(_result: MetadataResult) -> bool:
    return True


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
            for namespace, columns in ID_COLUMNS.items():
                asked = {one.value: one for one in identifiers if one.namespace == namespace}
                # One read per column, whatever the number of results.
                for column in columns if asked else ():
                    for key, value in session.execute(
                        column_ids(owner, column).where(column.in_(asked))
                    ):
                        identifier = asked.get(str(value))
                        if identifier is not None:
                            held.setdefault(identifier, LibraryTarget(owner, key))
            held.update(audible_held(session, owner, identifiers))
            unread = [
                one
                for one in identifiers
                if one.namespace not in ID_COLUMNS and one.namespace != "audible"
            ]
            if unread:
                for key, ids in key_ids(session, owner):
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
        identifiers = namespace_ids(result)
        item_key = item_key_from_external_ids(result.identifiers)
        record = MovieRecord(
            target,
            result.title,
            binding_aliases(result),
            result.year,
            (MovieEdition(MediaItem(target, item_key), is_default=True),),
            tmdb_id=numeric_id(identifiers, "tmdb"),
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
        numbering: SeriesNumbering | None = None,
        fetch_mappings: Callable[[int], tuple[XemMapping, ...] | None] | None = None,
    ) -> TvRecord:
        """Add a series; ``fetch_mappings`` answers for TheXEM in place of asking it.

        Without a ``numbering`` its metadata decides, so an add whose caller
        sees no such choice (a request) is numbered too (ADR-0098).
        """

        validate_metadata_result(result)
        if result.kind is not MetadataKind.SERIES:
            raise ValueError("series add requires series metadata")
        if not result.episodes:
            raise ValueError("series metadata requires a complete non-empty episode catalog")
        target = LibraryTarget(owner, target_key_from_external_ids(result))
        identifiers = namespace_ids(result)
        episodes = tuple(self._episode(target, episode) for episode in result.episodes)
        record = TvRecord(
            target,
            result.title,
            series_title_aliases(result),
            episodes,
            preferred_shape=shape_of(
                numbering or suggested_numbering(result) or SeriesNumbering.STANDARD
            ),
            tvdb_id=numeric_id(identifiers, "tvdb"),
            tmdb_id=numeric_id(identifiers, "tmdb"),
            imdb_id=identifiers.get("imdb"),
            original_country=result.original_country,
            year=result.year,
            # A new series has had no title removed; TheXEM fills scene
            # numbering below when the catalog is TVDB-numbered (ADR-0080).
            removed_aliases=(),
            scene_numbers=(),
        )
        if record.tvdb_id is not None and catalog_numbering(record) == "tvdb":
            xem_mappings = (fetch_mappings or self._fetch_scene_mappings)(record.tvdb_id)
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

    def prepare_series(
        self, result: MetadataResult, *, numbering: SeriesNumbering | None = None
    ) -> partial[TvRecord]:
        """``add_series`` with TheXEM already asked, so the add needs no network."""

        # Only a TVDB-numbered catalog takes scene numbers.
        tvdb_id = (
            numeric_id(namespace_ids(result), "tvdb")
            if any(episode.identifier.namespace == "tvdb" for episode in result.episodes)
            else None
        )
        mappings = None if tvdb_id is None else self._fetch_scene_mappings(tvdb_id)
        return partial(
            self.add_series, numbering=numbering, fetch_mappings=lambda _tvdb_id: mappings
        )

    def _fetch_scene_mappings(self, tvdb_id: int) -> tuple[XemMapping, ...] | None:
        if self._scene_numbers is None:
            return None
        return self._scene_numbers.fetch_mappings(tvdb_id)

    def populate_scene_numbers(self, target: LibraryTarget) -> bool:
        """Fetch TheXEM scene mappings for a held TVDB-numbered series outside the write lock."""

        if self._scene_numbers is None:
            return False
        try:
            held = self._library.tv_record(target)
        except LookupError:
            return False
        if held.tvdb_id is None or catalog_numbering(held) != "tvdb":
            return False
        xem_mappings = self._fetch_scene_mappings(held.tvdb_id)
        if not xem_mappings:
            return False
        changed = False

        def run() -> None:
            nonlocal changed
            try:
                current = self._library.tv_record(target)
            except LookupError:
                return
            if current.tvdb_id != held.tvdb_id or catalog_numbering(current) != "tvdb":
                return
            fetched = resolve_xem_scene_numbers(current.episodes, xem_mappings)
            if not fetched:
                return
            merged = merge_scene_numbers(
                current.scene_numbers or (), fetched, episodes=current.episodes
            )
            if merged == (current.scene_numbers or ()):
                return
            updated = replace(current, scene_numbers=merged)
            with store_session(self._engine) as session, session.begin():
                self._library._replace_tv(session, updated)
            changed = True

        self._writes.run(run)
        return changed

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
        audible_region, audible_asin = extract_audible_identity(result)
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
            binding_aliases(result),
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
            publisher=result.publisher,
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
            lookup_identifiers(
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
        identifiers = namespace_ids(result)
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
                    result.title, (*binding_aliases(result), *record.aliases, record.title)
                ),
                year=result.year if result.year is not None else record.year,
                tmdb_id=numeric_id(identifiers, "tmdb") or record.tmdb_id,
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
        import committed meanwhile is not undone. See ``merge_series``.
        """

        held = self._library.tv_record(target)
        # A catalog mixing numberings is refused before any provider is asked.
        catalog_numbering(held)
        stored = self._metadata.get(target)
        provider, result = fetch(
            MetadataKind.SERIES,
            lookup_identifiers(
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
        refreshed_tvdb = numeric_id(namespace_ids(result), "tvdb") or held.tvdb_id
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
            without_specials(result) if foreign_listing(held, result) else result,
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
            merged = merge_series(
                record,
                without_specials(result) if foreign else result,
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
        held_default = default_audiobook_edition(held)
        stored = self._metadata.get(target)
        primary_asin = held_default.audible_asin or held.asin
        primary_audible = (
            f"{held_default.audible_region}:{primary_asin}"
            if primary_asin is not None and held_default.audible_region
            else primary_asin
        )
        provider, result = fetch(
            MetadataKind.AUDIOBOOK,
            lookup_identifiers(
                stored.result.identifiers if stored is not None else (),
                (("audible", primary_audible),),
            ),
            None if stored is None else stored.provider_instance_key,
            lambda answer: audiobook_identity_refusal(held, answer),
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
            refusal = audiobook_identity_refusal(record, result)
            if refusal is not None:
                raise RefreshRefusedError(f"metadata provider {provider} {refusal}")
            default = default_audiobook_edition(record)
            authors = credits_for_role(result, "author")
            narrators = credits_for_role(result, "narrator")
            audible_region, audible_asin = extract_audible_identity(result)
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
                aliases=binding_aliases(result),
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
                publisher=result.publisher,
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
        return episode_record(target, value)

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
