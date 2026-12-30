"""Metadata provider search and candidate artwork."""

from __future__ import annotations

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from solarr import api_models as wire
from solarr.library.discovery import DEFAULT_SEARCH_RESULTS
from solarr.native import search_answer_payload
from solarr.routes.kernel import (
    ARTWORK_RESPONSES,
    LibraryRead,
    RuntimeDep,
    artwork_response,
    problem,
)
from solarr_plugin_api import MetadataIdentifier

#: A discovered title's artwork: a day. The identifier outlives the image.
_CANDIDATE_ARTWORK_CACHE = "public, max-age=86400"


def build_router() -> APIRouter:
    router = APIRouter(dependencies=[LibraryRead])

    @router.get(
        "/api/v1/metadata/search",
        operation_id="searchMetadata",
        response_model=wire.SearchAnswerResponse,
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
