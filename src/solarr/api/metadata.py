"""Metadata provider search and candidate artwork."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from solarr.api.kernel import (
    ARTWORK_RESPONSES,
    LibraryRead,
    RuntimeDep,
    artwork_response,
    problem,
)
from solarr.library.discovery import DEFAULT_SEARCH_RESULTS, SearchAnswer
from solarr.media import LibraryTarget
from solarr_plugin_api import MetadataCandidate, MetadataIdentifier

#: A discovered title's artwork: a day. The identifier outlives the image.
_CANDIDATE_ARTWORK_CACHE = "public, max-age=86400"


def build_router() -> APIRouter:
    router = APIRouter(dependencies=[LibraryRead])

    @router.get(
        "/api/v1/metadata/search",
        operation_id="searchMetadata",
        response_model=SearchAnswerResponse,
    )
    def search_metadata(
        host: RuntimeDep,
        query: str,
        kind: str | None = None,
        limit: int = DEFAULT_SEARCH_RESULTS,
    ) -> dict[str, object]:
        """One search across the media kinds this host can add.

        ``kind`` narrows the search; omitting it is the unified question, which
        leaves audiobooks out, and
        the answer names any kind that could not be searched rather than
        letting a missing provider read as "nothing matched".
        """

        try:
            answer = host.discovery.search(
                query, kinds=() if kind is None else (kind,), limit=limit
            )
        except (LookupError, ValueError) as error:
            raise problem(error) from None
        # What this search already learned is what the poster route serves the
        # thumbnails from, so twenty rows cost no further provider calls.
        host.posters.remember(answer.candidates)
        return search_answer_payload(answer)

    @router.get(
        "/api/v1/metadata/{namespace}/{identifier}/poster",
        operation_id="readMetadataPoster",
        response_class=Response,
        responses=ARTWORK_RESPONSES,
    )
    async def read_metadata_poster(
        namespace: str, identifier: str, request: Request, host: RuntimeDep
    ) -> Response:
        """The cover art for one discovered title, served by this host.

        The browser is never handed a provider's own URL (ADR-0038). It asks
        for the identifier it already has, and this host resolves that through
        the configured provider, fetches the image once and serves the bytes
        from its own cache.

        A day rather than forever: a candidate is not yet a library fact, and
        the identifier is stable while the artwork behind it is a provider's to
        replace.
        """

        # Resolving an identifier may ask the provider, in the worker pool.
        url = await run_in_threadpool(
            host.posters.poster_url, MetadataIdentifier(namespace, identifier)
        )
        return await artwork_response(host, request, url, cache_control=_CANDIDATE_ARTWORK_CACHE)

    return router


class HeldTargetResponse(BaseModel):
    """The library title a discovery hit already is."""

    owner: str
    key: str


class MetadataCandidateResponse(BaseModel):
    """One discovery hit as a client chooses from it.

    ``held`` is null for a title to add; only an add turns a candidate into a
    library fact. ``namespace`` and ``id`` are repeated back to the
    host verbatim, which is what makes the add idempotent.
    """

    kind: str
    namespace: str
    id: str
    title: str
    original_title: str
    year: int | None
    overview: str
    #: Whether ``GET /api/v1/metadata/{namespace}/{id}/poster`` answers an
    #: image. The provider's own URL is deliberately not on this document: the
    #: browser must never be handed a CDN address to load (ADR-0038).
    poster: bool
    held: HeldTargetResponse | None
    authors: list[str]
    narrators: list[str]
    abridged: bool | None


class UnavailableKindResponse(BaseModel):
    """A kind this host cannot search right now, and its own reason why."""

    kind: str
    reason: str
    #: No enabled metadata source covers the kind at all, as opposed to one that failed.
    no_source: bool


class SearchAnswerResponse(BaseModel):
    """One search across every media kind this host can add."""

    term: str
    candidates: list[MetadataCandidateResponse]
    unavailable: list[UnavailableKindResponse]
    #: The kinds that answered.
    searched: list[str]


def metadata_candidate_payload(
    candidate: MetadataCandidate, held: LibraryTarget | None
) -> dict[str, object]:
    """One discovery hit as a client chooses from it.

    ``kind`` is the media kind the add must be told, and ``namespace``/``id``
    are the identifier it must repeat verbatim. ``held`` is the title the
    library already has under that identifier, so it is opened, not added again.
    """

    return {
        "kind": candidate.kind.value,
        "namespace": candidate.identifier.namespace,
        "id": candidate.identifier.value,
        "title": candidate.title,
        "original_title": candidate.original_title,
        "year": candidate.year,
        "overview": candidate.overview,
        # The flag, never the provider's own URL: the browser loads artwork
        # from this host's poster route and never from a provider CDN
        # (ADR-0038).
        "poster": bool(candidate.poster_url),
        "held": None if held is None else {"owner": held.owner, "key": held.key},
        "authors": list(candidate.authors),
        "narrators": list(candidate.narrators),
        "abridged": candidate.abridged,
    }


def search_answer_payload(answer: SearchAnswer) -> dict[str, object]:
    return {
        "term": answer.term,
        "candidates": [
            metadata_candidate_payload(item, answer.held.get(item)) for item in answer.candidates
        ],
        "unavailable": [
            {"kind": kind, "reason": reason, "no_source": kind in answer.without_source}
            for kind, reason in sorted(answer.unavailable.items())
        ],
        "searched": list(answer.searched),
    }
