"""What a requester reads before asking: search, a title and its poster.

Everything comes from the sources but for two things: the reader's own requests,
and the marks saying how much of a title is already there. Of the library
nothing else is told, and nothing where it cannot be told which title is meant.
What was looked up is remembered apart from the library's, so requesters cannot
fill its caches.
"""

from __future__ import annotations

import logging
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cache
from threading import Lock

from anyio import CapacityLimiter, to_thread
from anyio.lowlevel import RunVar
from sqlalchemy.exc import SQLAlchemyError

from solarr.accounts import AccountService
from solarr.artwork import Artwork, ArtworkFetchError, ArtworkService, poster_url_of
from solarr.discovery import DEFAULT_SEARCH_RESULTS, DiscoveryService, once_per_title
from solarr.log_text import strip_urls
from solarr.media import ItemGroup, LibraryTarget, RequestableModule, requestable_module
from solarr.media_types import MediaTypeDescriptor, MediaTypeRegistry
from solarr.metadata import AnswerCache, MetadataProviderService, UnservedNamespace
from solarr.plugins import ActivationError
from solarr.request_status import Holding, RequestStatusService
from solarr.storage.requests import RequestStore, TitleRequest, sharing_an_id
from solarr.title_requests import RequestRefused, RequestService
from solarr_plugin_api import (
    MetadataCandidate,
    MetadataIdentifier,
    MetadataLookup,
    MetadataQuery,
    MetadataResult,
)

__all__ = [
    "BROWSED_ARTWORK_BYTES",
    "BROWSED_HELD",
    "BROWSED_LIFETIME",
    "POSTERS_HELD",
    "POSTER_LOOKUPS",
    "FoundTitle",
    "RequestBrowser",
    "RequestableTitle",
    "SourceUnavailable",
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
#: Posters looked up at once, on threads apart from the pool the host's reads
#: run in, so a source that hangs holds up only posters.
POSTER_LOOKUPS = 4

_LOOKUPS: RunVar[CapacityLimiter] = RunVar("request_poster_lookups")

#: The one refusal for what does not exist and what may not be seen.
_NOT_FOUND = "no such title"

_SOURCE_FAILURES = (ActivationError, LookupError, ValueError)


class SourceUnavailable(Exception):
    """A source failed or is not set up. Says nothing of why; the log does."""

    def __init__(self) -> None:
        super().__init__("the source is not available")


@dataclass(frozen=True, slots=True)
class FoundTitle:
    """One search result, and how much of it is already there."""

    candidate: MetadataCandidate
    holding: Holding | None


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
        media_types: MediaTypeRegistry,
    ) -> None:
        self._accounts = accounts
        self._store = store
        self._requests = requests
        self._providers = providers
        self._answers = answers
        self._artwork = artwork
        self._discovery = discovery
        self._status = status
        self._media_types = media_types
        self._guard = Lock()
        #: (media type, identifier) to the address a source listed.
        self._posters: OrderedDict[tuple[str, MetadataIdentifier], str] = OrderedDict()

    def search(self, user_id: int, kind: str, term: str) -> tuple[FoundTitle, ...]:
        """What the sources list for a term, each title from one of them.

        Raises ``LookupError`` for a media type the person may not request,
        ``ValueError`` for a blank term and :class:`SourceUnavailable`.
        """

        descriptor = self._media_type(kind)
        if not self._may_request(user_id, kind):
            raise LookupError(_NOT_FOUND)
        if not (cleaned := term.strip()):
            raise ValueError("search term must be non-blank")
        query = MetadataQuery(descriptor.metadata_kind, cleaned, limit=DEFAULT_SEARCH_RESULTS)
        try:
            found = self._providers.discover(query, answers=self._answers)
        except _SOURCE_FAILURES as error:
            raise self._unavailable(f"searching for {kind} titles", error) from None
        held = self._discovery.held_candidates(found)
        offered = once_per_title(found, held)
        self._remember(kind, offered)
        marked = self._markable(descriptor, {one: held[one] for one in offered if one in held})
        holdings = self._status.holdings({target: (None,) for target in marked.values()})
        return tuple(
            FoundTitle(one, holdings.get((marked[one], None)) if one in marked else None)
            for one in offered
        )

    def title(self, user_id: int, kind: str, identifier: MetadataIdentifier) -> RequestableTitle:
        """One title from its source.

        Answered for a media type the person may request, and for a title of
        that type they requested. Raises ``LookupError`` otherwise, as for an
        id no source knows, and :class:`SourceUnavailable`.
        """

        descriptor, metadata, matched = self._described(user_id, kind, identifier)
        requestable = requestable_module(descriptor.requestable, descriptor.owner)
        parts = requestable.request_parts(metadata)
        holding, part_holdings = self._holdings(descriptor.owner, metadata, parts or ())
        return RequestableTitle(kind, metadata, parts, matched, holding, part_holdings)

    def _described(
        self, user_id: int, kind: str, identifier: MetadataIdentifier
    ) -> tuple[MediaTypeDescriptor, MetadataResult, tuple[TitleRequest, ...]]:
        """What :meth:`title` says without looking at the library."""

        descriptor = self._media_type(kind)
        allowed = self._may_request(user_id, kind)
        own = [request for request in self._store.of_user(user_id) if request.kind == kind]
        if not allowed and not own:
            raise LookupError(_NOT_FOUND)
        lookup = MetadataLookup(descriptor.metadata_kind, identifier)
        try:
            _, metadata = self._providers.resolve_with_provider(lookup, answers=self._answers)
        except UnservedNamespace:
            raise LookupError(_NOT_FOUND) from None
        except _SOURCE_FAILURES as error:
            named = f"{kind} {identifier.namespace}:{identifier.value!r}"
            raise self._unavailable(f"looking up {named}", error) from None
        if metadata is None:
            raise LookupError(_NOT_FOUND)
        matched = sharing_an_id(own, identifier, metadata.identifiers)
        if not allowed and not matched:
            raise LookupError(_NOT_FOUND)
        return descriptor, metadata, matched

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
        removing = self._requests.being_removed()
        requestable = requestable_module(descriptor.requestable, descriptor.owner)
        answer: dict[MetadataCandidate, LibraryTarget] = {}
        # Asked of the media types once, however many results are held.
        library = cache(self._library)
        for candidate, target in held.items():
            if target in removing:
                continue
            stated = MetadataResult(
                candidate.kind, candidate.title, (candidate.identifier,), year=candidate.year
            )
            if requestable.request_parts(stated) is None and self._disputed(
                library, target, stated
            ):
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
        if self._disputed(self._library, target, metadata):
            return None, {}
        holdings = self._status.holdings({target: (None, *(group.key for group in parts))})
        return holdings.get((target, None)), {
            group.key: holdings[target, group.key]
            for group in parts
            if (target, group.key) in holdings
        }

    def _library(self, owner: str) -> RequestableModule:
        """The owner's whole library, which is kept between calls."""

        return requestable_module(self._media_types.module_for(owner), owner)

    def _disputed(
        self,
        library: Callable[[str], RequestableModule],
        target: LibraryTarget,
        metadata: MetadataResult,
    ) -> bool:
        """Whether what is held may not be what the metadata names."""

        try:
            reason = library(target.owner).request_refusal(target, metadata, ())
        except SQLAlchemyError:
            raise
        except Exception:  # A title that cannot be read has no mark.
            logger.exception("%s/%s cannot be read", target.owner, target.key)
            return True
        return reason is not None

    async def poster(self, user_id: int, kind: str, identifier: MetadataIdentifier) -> Artwork:
        """The poster of a title :meth:`title` answers for; ``LookupError`` for none."""

        url = await to_thread.run_sync(self._listed_poster, user_id, kind, identifier)
        if url is None:
            try:
                limiter = _LOOKUPS.get()
            except LookupError:
                limiter = CapacityLimiter(POSTER_LOOKUPS)
                _LOOKUPS.set(limiter)
            _, metadata, _ = await to_thread.run_sync(
                self._described, user_id, kind, identifier, limiter=limiter
            )
            url = poster_url_of(metadata)
        if not url:
            raise LookupError(_NOT_FOUND)
        try:
            return await self._artwork.serve(url)
        except ArtworkFetchError as error:
            raise self._unavailable("fetching a poster", error) from None

    def _remember(self, kind: str, candidates: tuple[MetadataCandidate, ...]) -> None:
        with self._guard:
            for candidate in candidates:
                if candidate.poster_url:
                    self._posters[kind, candidate.identifier] = candidate.poster_url
                    self._posters.move_to_end((kind, candidate.identifier))
            while len(self._posters) > POSTERS_HELD:
                self._posters.popitem(last=False)

    def _listed_poster(self, user_id: int, kind: str, identifier: MetadataIdentifier) -> str | None:
        """The address a search listed, for a person who may request the type."""

        self._media_type(kind)
        if not self._may_request(user_id, kind):
            return None
        with self._guard:
            return self._posters.get((kind, identifier))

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
