"""What a requester reads before asking: search, a title and its poster.

Everything comes from the sources but for two things: the reader's own requests,
and the marks saying how much of a title is already there. Of the library
nothing else is told, and nothing where it cannot be told which title is meant.
A title that cannot be read has no mark, and the others keep theirs.
What was looked up is remembered apart from the library's, so requesters cannot
fill its caches.
"""

from __future__ import annotations

import logging
from collections import OrderedDict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from threading import Lock

from anyio import CapacityLimiter, to_thread
from anyio.lowlevel import RunVar
from sqlalchemy.exc import SQLAlchemyError

from solarr.accounts.service import AccountService
from solarr.library.artwork import (
    Artwork,
    ArtworkFetchError,
    ArtworkService,
    fanart_url_of,
    poster_url_of,
)
from solarr.library.discovery import DEFAULT_SEARCH_RESULTS, DiscoveryService, once_per_title
from solarr.library.media_types import MediaTypeDescriptor
from solarr.log_text import strip_urls
from solarr.media import ItemGroup, LibraryTarget, RequestablePartItem, requestable_module
from solarr.plugins.metadata import AnswerCache, MetadataProviderService
from solarr.plugins.registry import ActivationError
from solarr.requests.service import (
    BridgeIdentifierCache,
    RequestRefused,
    RequestService,
    SourceUnavailable,
    resolve_requestable,
)
from solarr.requests.status import Holding, RequestStatus, RequestStatusService
from solarr.storage.requests import RequestStore, TitleRequest, sharing_an_id
from solarr_plugin_api import (
    DiscoveryFeed,
    MetadataBridgeResult,
    MetadataCandidate,
    MetadataDiscoveryQuery,
    MetadataIdentifier,
    MetadataKind,
    MetadataQuery,
    MetadataRating,
    MetadataResult,
)

__all__ = [
    "BACKDROPS_HELD",
    "BROWSED_ARTWORK_BYTES",
    "BROWSED_HELD",
    "BROWSED_LIFETIME",
    "POSTERS_HELD",
    "POSTER_LOOKUPS",
    "BridgeIdentifierCache",
    "BrowsedFeed",
    "FoundTitle",
    "RequestBrowser",
    "RequestableTitle",
    "SourceUnavailable",
    "resolve_requestable",
]

logger = logging.getLogger(__name__)

#: How long what was looked up for a requester is given again.
BROWSED_LIFETIME = 10 * 60.0
#: Answers held at once: searches and titles. A series of a thousand episodes
#: takes about 0.7 MB, so these stay under 100 MB even if all are that long.
BROWSED_HELD = 128
#: Disk the requesters' posters may take: anyone may walk ids.
BROWSED_ARTWORK_BYTES = 256 * 1024 * 1024
#: Poster addresses remembered from what requesters searched.
POSTERS_HELD = 2048
#: Backdrop addresses remembered from what requesters browsed or searched.
BACKDROPS_HELD = 2048
#: Posters looked up at once, on threads apart from the pool the host's reads
#: run in, so a source that hangs holds up only posters.
POSTER_LOOKUPS = 4

_LOOKUPS: RunVar[CapacityLimiter] = RunVar("request_poster_lookups")

#: The one refusal for what does not exist and what may not be seen.
_NOT_FOUND = "no such title"

_SOURCE_FAILURES = (ActivationError, LookupError, ValueError, OSError)

#: Active request-status precedence for card badges (``removed`` is excluded).
_REQUEST_STATUS_ORDER: Mapping[RequestStatus, int] = {
    "downloading": 0,
    "searching": 1,
    "on_hold": 2,
    "partly_available": 3,
    "not_found_yet": 4,
    "not_out_yet": 5,
    "available": 6,
}


@dataclass(frozen=True, slots=True)
class FoundTitle:
    """One search or discovery result, how much is there, and its request status."""

    candidate: MetadataCandidate
    holding: Holding | None
    request_status: RequestStatus | None = None


@dataclass(frozen=True, slots=True)
class BrowsedFeed:
    """One page of discovery results plus per-kind availability states."""

    items: tuple[FoundTitle, ...]
    has_more: bool
    unsupported_kinds: tuple[str, ...]
    unavailable_kinds: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RequestableTitle:
    """A title as the sources describe it, what the reader asked of it, and what
    is already there."""

    kind: str
    metadata: MetadataResult
    #: None for a title that is not divided.
    parts: tuple[ItemGroup, ...] | None
    #: The reader's own, matched by any shared id.
    requests: tuple[TitleRequest, ...]
    holding: Holding | None
    #: By part key; a part without a mark is left out.
    part_holdings: Mapping[str, Holding]
    #: False for a read-only bridge summary with no native catalog match.
    requestable: bool = True
    has_backdrop: bool = False


def _bridge_summary(kind: MetadataKind, bridge: MetadataBridgeResult) -> MetadataResult:
    ratings = (
        (MetadataRating("bridge", bridge.rating, bridge.rating_votes),)
        if bridge.rating is not None
        else ()
    )
    return MetadataResult(
        kind=kind,
        title=bridge.title,
        identifiers=bridge.identifiers,
        year=bridge.year,
        overview=bridge.overview,
        genres=bridge.genres,
        runtime_minutes=bridge.runtime_minutes,
        images=bridge.images,
        trailer_id=bridge.trailer_id,
        network=bridge.network,
        status=bridge.status,
        ratings=ratings,
    )


def _roll_up_request_status(states: Iterable[RequestStatus]) -> RequestStatus | None:
    active = [status for status in states if status in _REQUEST_STATUS_ORDER]
    if not active:
        return None
    return min(active, key=_REQUEST_STATUS_ORDER.__getitem__)


def _interleave(
    answers: Sequence[tuple[MetadataCandidate, ...]], limit: int | None = None
) -> tuple[MetadataCandidate, ...]:
    merged: list[MetadataCandidate] = []
    for index in range(max((len(answer) for answer in answers), default=0)):
        for answer in answers:
            if index < len(answer):
                merged.append(answer[index])
                if limit is not None and len(merged) == limit:
                    return tuple(merged)
    return tuple(merged)


def _lookup_limiter() -> CapacityLimiter:
    try:
        return _LOOKUPS.get()
    except LookupError:
        limiter = CapacityLimiter(POSTER_LOOKUPS)
        _LOOKUPS.set(limiter)
        return limiter


class RequestBrowser:
    def __init__(
        self,
        accounts: AccountService,
        store: RequestStore,
        requests: RequestService,
        providers: MetadataProviderService,
        answers: AnswerCache,
        artwork: ArtworkService,
        discovery: DiscoveryService,
        status: RequestStatusService,
        being_removed: Callable[[], Collection[LibraryTarget]],
        stored_poster: Callable[[LibraryTarget], str],
        *,
        bridge_cache: BridgeIdentifierCache | None = None,
    ) -> None:
        self._accounts = accounts
        self._store = store
        self._requests = requests
        self._providers = providers
        self._answers = answers
        self._artwork = artwork
        self._discovery = discovery
        self._status = status
        self._being_removed = being_removed
        self._stored_poster = stored_poster
        self._bridge_cache = bridge_cache if bridge_cache is not None else requests.bridge_cache
        self._guard = Lock()
        #: (media type, identifier) to the address a source listed.
        self._posters: OrderedDict[tuple[str, MetadataIdentifier], str] = OrderedDict()
        self._backdrops: OrderedDict[tuple[str, MetadataIdentifier], str] = OrderedDict()

    def browse(
        self, user_id: int, kind: str | Sequence[str], feed: DiscoveryFeed, page: int = 1
    ) -> BrowsedFeed:
        """Browse one page of a discovery feed across one, several, or ``"all"`` kinds.

        Kinds whose providers do not support browsing land in
        ``unsupported_kinds``; kinds whose browse call fails land in
        ``unavailable_kinds`` without hiding working kinds.
        """

        descriptors = self._target_kinds(user_id, kind)
        if page < 1:
            raise ValueError("page must be positive")
        unsupported: list[str] = []
        unavailable: list[str] = []
        per_kind: list[tuple[MetadataCandidate, ...]] = []
        has_more = False
        by_kind = {descriptor.metadata_kind.value: descriptor for descriptor in descriptors}
        for descriptor in descriptors:
            name = descriptor.metadata_kind.value
            if not self._providers.supports_browse(descriptor.metadata_kind):
                unsupported.append(name)
                continue
            query = MetadataDiscoveryQuery(
                descriptor.metadata_kind, feed, limit=DEFAULT_SEARCH_RESULTS, page=page
            )
            try:
                result = self._providers.browse(query, answers=self._answers)
            except _SOURCE_FAILURES as error:
                self._unavailable(f"browsing {name} {feed.value} feed", error)
                unavailable.append(name)
                continue
            if result.has_more:
                has_more = True
            per_kind.append(result.candidates)
        if not per_kind:
            return BrowsedFeed((), False, tuple(unsupported), tuple(unavailable))
        offered, held = self._dedupe_and_remember(per_kind, limit=None)
        items = self._annotate(user_id, offered, held, by_kind)
        return BrowsedFeed(items, has_more, tuple(unsupported), tuple(unavailable))

    def search(self, user_id: int, kind: str | Sequence[str], term: str) -> tuple[FoundTitle, ...]:
        """What the sources list for a term, each title from one of them.

        Accepts one kind, several kinds, or ``"all"`` allowed and set-up kinds.
        Raises ``LookupError`` for a media type the person may not request,
        ``ValueError`` for a blank term and :class:`SourceUnavailable`.
        """

        descriptors = self._target_kinds(user_id, kind)
        if not (cleaned := term.strip()):
            raise ValueError("search term must be non-blank")
        by_kind = {descriptor.metadata_kind.value: descriptor for descriptor in descriptors}
        per_kind: list[tuple[MetadataCandidate, ...]] = []
        first_error: SourceUnavailable | None = None
        multi = len(descriptors) > 1
        for descriptor in descriptors:
            name = descriptor.metadata_kind.value
            query = MetadataQuery(descriptor.metadata_kind, cleaned, limit=DEFAULT_SEARCH_RESULTS)
            try:
                found = self._providers.discover(query, answers=self._answers)
            except _SOURCE_FAILURES as error:
                failure = self._unavailable(f"searching for {name} titles", error)
                if not multi:
                    raise failure from None
                first_error = first_error or failure
                continue
            per_kind.append(found)
        if not per_kind:
            if first_error is not None:
                raise first_error
            return ()
        limit = DEFAULT_SEARCH_RESULTS if multi else None
        offered, held = self._dedupe_and_remember(per_kind, limit=limit)
        return self._annotate(user_id, offered, held, by_kind)

    def title(self, user_id: int, kind: str, identifier: MetadataIdentifier) -> RequestableTitle:
        """One title from its source.

        Answered for a media type the person may request, and for a title of
        that type they requested. Raises ``LookupError`` otherwise, as for an
        id no source knows, and :class:`SourceUnavailable`.
        """

        descriptor, metadata, matched, is_requestable = self._described(user_id, kind, identifier)
        requestable = requestable_module(descriptor.requestable, descriptor.owner)
        parts = requestable.request_parts(metadata)
        holding, part_holdings = (
            self._holdings(descriptor.owner, metadata, parts or ())
            if is_requestable
            else (None, {})
        )
        return RequestableTitle(
            kind,
            metadata,
            parts,
            matched,
            holding,
            part_holdings,
            requestable=is_requestable,
            has_backdrop=bool(fanart_url_of(metadata)),
        )

    def part_items(
        self, user_id: int, kind: str, identifier: MetadataIdentifier, part_key: str
    ) -> tuple[RequestablePartItem, ...]:
        """Items within one requestable part of a title :meth:`title` answers for."""

        descriptor, metadata, _, is_requestable = self._described(user_id, kind, identifier)
        if not is_requestable:
            return ()
        requestable = requestable_module(descriptor.requestable, descriptor.owner)
        return requestable.request_part_items(metadata, part_key)

    def _described(
        self, user_id: int, kind: str, identifier: MetadataIdentifier
    ) -> tuple[MediaTypeDescriptor, MetadataResult, tuple[TitleRequest, ...], bool]:
        """What :meth:`title` says without looking at the library."""

        descriptor = self._media_type(kind)
        allowed = self._may_request(user_id, kind)
        own = [request for request in self._store.of_user(user_id) if request.kind == kind]
        if not allowed and not own:
            raise LookupError(_NOT_FOUND)
        try:
            resolved = resolve_requestable(
                self._providers,
                descriptor,
                identifier,
                answers=self._answers,
                bridge_cache=self._bridge_cache,
            )
        except SourceUnavailable as error:
            if error.reason:
                logger.info("%s", error.reason)
            raise SourceUnavailable() from None
        if resolved is None:
            raise LookupError(_NOT_FOUND)
        if resolved.requestable and resolved.metadata is not None:
            metadata = resolved.metadata
            is_requestable = True
        elif resolved.bridge_summary is not None:
            metadata = _bridge_summary(descriptor.metadata_kind, resolved.bridge_summary)
            is_requestable = False
        else:
            raise LookupError(_NOT_FOUND)
        matched = sharing_an_id(own, identifier, metadata.identifiers)
        if not allowed and not matched:
            raise LookupError(_NOT_FOUND)
        return descriptor, metadata, matched, is_requestable

    def _dedupe_and_remember(
        self, per_kind: Sequence[tuple[MetadataCandidate, ...]], *, limit: int | None
    ) -> tuple[tuple[MetadataCandidate, ...], Mapping[MetadataCandidate, LibraryTarget]]:
        all_hits = [hit for answer in per_kind for hit in answer]
        held = self._held_with_bridged(all_hits)
        deduped = [once_per_title(answer, held) for answer in per_kind]
        offered = deduped[0] if len(deduped) == 1 else _interleave(deduped, limit)
        self._remember(offered)
        return offered, held

    def _held_with_bridged(
        self, candidates: Sequence[MetadataCandidate]
    ) -> Mapping[MetadataCandidate, LibraryTarget]:
        held = dict(self._discovery.held_candidates(candidates))
        probes: dict[MetadataCandidate, MetadataCandidate] = {}
        for candidate in candidates:
            if candidate in held:
                continue
            bridged = self._bridge_cache.get(candidate.kind.value, candidate.identifier)
            if bridged is None:
                continue
            probe = MetadataCandidate(candidate.kind, bridged, candidate.title, year=candidate.year)
            probes[probe] = candidate
        if probes:
            for probe, target in self._discovery.held_candidates(tuple(probes)).items():
                held[probes[probe]] = target
        return held

    def _annotate(
        self,
        user_id: int,
        offered: tuple[MetadataCandidate, ...],
        held: Mapping[MetadataCandidate, LibraryTarget],
        by_kind: Mapping[str, MediaTypeDescriptor],
    ) -> tuple[FoundTitle, ...]:
        marked: dict[MetadataCandidate, LibraryTarget] = {}
        for name, descriptor in by_kind.items():
            subset = {one: held[one] for one in offered if one.kind.value == name and one in held}
            marked.update(self._markable(descriptor, subset))
        holdings = self._status.holdings({target: (None,) for target in marked.values()})
        own = [request for request in self._store.of_user(user_id) if request.kind in by_kind]
        per_candidate: dict[MetadataCandidate, list[TitleRequest]] = {}
        matched_by_id: dict[int, TitleRequest] = {}
        if own:
            for one in offered:
                ids = {one.identifier}
                bridged = self._bridge_cache.get(one.kind.value, one.identifier)
                if bridged is not None:
                    ids.add(bridged)
                target = marked.get(one)
                hits = [
                    req
                    for req in own
                    if req.kind == one.kind.value
                    and (
                        ids.intersection(req.identifiers)
                        or (target is not None and req.target == target)
                    )
                ]
                if hits:
                    per_candidate[one] = hits
                    for req in hits:
                        matched_by_id[req.id] = req
        states = self._status.of(tuple(matched_by_id.values())) if matched_by_id else {}
        return tuple(
            FoundTitle(
                one,
                holdings.get((marked[one], None)) if one in marked else None,
                _roll_up_request_status(
                    states[req.id].status for req in per_candidate.get(one, ()) if req.id in states
                ),
            )
            for one in offered
        )

    def _markable(
        self,
        descriptor: MediaTypeDescriptor,
        held: Mapping[MetadataCandidate, LibraryTarget],
    ) -> Mapping[MetadataCandidate, LibraryTarget]:
        """The held results whose availability may be told.

        A result states one id, a title and a year. Where the type divides
        nothing that is enough to ask whether the id is another edition's.
        """

        if not held:
            return {}
        removing = self._being_removed()
        requestable = requestable_module(descriptor.requestable, descriptor.owner)
        answer: dict[MetadataCandidate, LibraryTarget] = {}
        for candidate, target in held.items():
            if target in removing:
                continue
            identifier = (
                self._bridge_cache.get(candidate.kind.value, candidate.identifier)
                or candidate.identifier
            )
            stated = MetadataResult(
                candidate.kind, candidate.title, (identifier,), year=candidate.year
            )
            if requestable.request_parts(stated) is None and self._disputed(target, stated):
                continue
            answer[candidate] = target
        return answer

    def _holdings(
        self, owner: str, metadata: MetadataResult, parts: tuple[ItemGroup, ...]
    ) -> tuple[Holding | None, Mapping[str, Holding]]:
        """The marks of the title the metadata describes and of its parts."""

        target, doubt = self._requests.find_held(owner, metadata)
        if target is None or doubt is not None:
            return None, {}
        if self._disputed(target, metadata):
            return None, {}
        holdings = self._status.holdings({target: (None, *(group.key for group in parts))})
        return holdings.get((target, None)), {
            group.key: holdings[target, group.key]
            for group in parts
            if (target, group.key) in holdings
        }

    def _disputed(self, target: LibraryTarget, metadata: MetadataResult) -> bool:
        """Whether what is held may not be what the metadata names."""

        try:
            module = self._requests.module(target.owner, target.key)
            reason = module.request_refusal(target, metadata, ())
        except SQLAlchemyError:
            raise
        except Exception:  # noqa: BLE001 -- a title that cannot be read has no mark
            self._status.report(target)
            return True
        return reason is not None

    async def poster(self, user_id: int, kind: str, identifier: MetadataIdentifier) -> Artwork:
        """The poster of a title :meth:`title` answers for; ``LookupError`` for none.

        Of a title the person asked for and the library holds, from the metadata
        stored with it: their list shows many, and no source is asked for those.
        """

        url = await to_thread.run_sync(self._requested_poster, user_id, kind, identifier)
        if url:
            return await self._serve_url(url, "fetching a poster")
        return await self._serve_artwork(
            user_id, kind, identifier, self._posters, poster_url_of, "fetching a poster"
        )

    def _requested_poster(self, user_id: int, kind: str, identifier: MetadataIdentifier) -> str:
        self._media_type(kind)
        for request in self._store.of_user(user_id):
            if (
                request.kind == kind
                and request.target is not None
                and identifier in request.identifiers
            ):
                return self._stored_poster(request.target)
        return ""

    async def backdrop(self, user_id: int, kind: str, identifier: MetadataIdentifier) -> Artwork:
        """The backdrop of a title :meth:`title` answers for; ``LookupError`` for none."""

        return await self._serve_artwork(
            user_id, kind, identifier, self._backdrops, fanart_url_of, "fetching a backdrop"
        )

    async def part_item_image(
        self, user_id: int, kind: str, identifier: MetadataIdentifier, part_key: str, code: str
    ) -> Artwork:
        """The still of one item :meth:`part_items` lists; ``LookupError`` for none."""

        items = await to_thread.run_sync(
            self.part_items, user_id, kind, identifier, part_key, limiter=_lookup_limiter()
        )
        # A season can list one number twice.
        url = next((item.image_url for item in items if item.code == code and item.image_url), "")
        return await self._serve_url(url, "fetching an episode image")

    async def _serve_artwork(
        self,
        user_id: int,
        kind: str,
        identifier: MetadataIdentifier,
        cache: OrderedDict[tuple[str, MetadataIdentifier], str],
        extract: Callable[[MetadataResult], str],
        doing: str,
    ) -> Artwork:
        url = await to_thread.run_sync(self._listed_art, cache, user_id, kind, identifier)
        if url is None:
            _, metadata, _, _ = await to_thread.run_sync(
                self._described, user_id, kind, identifier, limiter=_lookup_limiter()
            )
            url = extract(metadata)
        return await self._serve_url(url, doing)

    async def _serve_url(self, url: str, doing: str) -> Artwork:
        if not url:
            raise LookupError(_NOT_FOUND)
        try:
            return await self._artwork.serve(url)
        except ArtworkFetchError as error:
            raise self._unavailable(doing, error) from None

    def _remember(self, candidates: tuple[MetadataCandidate, ...]) -> None:
        with self._guard:
            for candidate in candidates:
                key = (candidate.kind.value, candidate.identifier)
                if candidate.poster_url:
                    self._posters[key] = candidate.poster_url
                    self._posters.move_to_end(key)
                if candidate.backdrop_url:
                    self._backdrops[key] = candidate.backdrop_url
                    self._backdrops.move_to_end(key)
            while len(self._posters) > POSTERS_HELD:
                self._posters.popitem(last=False)
            while len(self._backdrops) > BACKDROPS_HELD:
                self._backdrops.popitem(last=False)

    def _listed_art(
        self,
        cache: OrderedDict[tuple[str, MetadataIdentifier], str],
        user_id: int,
        kind: str,
        identifier: MetadataIdentifier,
    ) -> str | None:
        """The address a search or feed listed, for a person who may request the type."""

        self._media_type(kind)
        if not self._may_request(user_id, kind):
            return None
        with self._guard:
            return cache.get((kind, identifier))

    def _target_kinds(
        self, user_id: int, kind: str | Sequence[str]
    ) -> tuple[MediaTypeDescriptor, ...]:
        requested = (kind,) if isinstance(kind, str) else tuple(dict.fromkeys(kind))
        if not requested:
            raise ValueError("at least one media kind is required")
        if "all" in requested:
            if len(requested) > 1:
                raise ValueError("cannot combine 'all' with specific media kinds")
            descriptors = tuple(
                self._media_type(name)
                for name in self._discovery.kinds
                if self._may_request(user_id, name)
                and self._requests.defaults.get(name) is not None
            )
            if not descriptors:
                raise LookupError(_NOT_FOUND)
            return descriptors
        validated = {}
        for name in requested:
            descriptor = self._media_type(name)
            if not self._may_request(user_id, name):
                raise LookupError(_NOT_FOUND)
            validated[name] = descriptor
        if len(validated) == 1:
            return (next(iter(validated.values())),)
        # Keep host discovery order for deterministic interleaving, and only
        # query kinds that are set up (matching ``all``).
        ordered = [name for name in self._discovery.kinds if name in validated]
        ordered.extend(name for name in validated if name not in ordered)
        descriptors = tuple(
            validated[name] for name in ordered if self._requests.defaults.get(name) is not None
        )
        if not descriptors:
            raise LookupError(_NOT_FOUND)
        return descriptors

    def _media_type(self, kind: str) -> MediaTypeDescriptor:
        try:
            return self._requests.media_type(kind)
        except RequestRefused:
            raise LookupError(_NOT_FOUND) from None

    def _may_request(self, user_id: int, kind: str) -> bool:
        return self._requests.allowance(self._accounts.get(user_id), kind) is not None

    def _unavailable(self, doing: str, error: Exception) -> SourceUnavailable:
        logger.info("%s failed: %s: %s", doing, type(error).__name__, strip_urls(str(error)))
        return SourceUnavailable()
