"""The server-sent change feed."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from time import monotonic

from fastapi import APIRouter, Request
from fastapi.sse import EventSourceResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from solarr.api.kernel import LibraryRead, runtime_of
from solarr.changefeed import ChangeEvent, ChangeFeed
from solarr.host import HostApiKey

#: How long the change feed's generator waits for a notice before yielding
#: control. Nothing is written when the wait expires — FastAPI's own SSE
#: transport inserts the idle keepalive comment on the same 15 second cadence —
#: but the generator has to come back for the disconnect check, or a browser
#: that closed a quiet stream would hold a subscription until the host's next
#: write.
CHANGE_FEED_IDLE_SECONDS = 15.0


def build_router(*, changes: ChangeFeed, host_key: HostApiKey) -> APIRouter:
    router = APIRouter()

    @router.get(
        "/api/v1/events",
        operation_id="readChangeFeed",
        response_class=EventSourceResponse,
    )
    async def read_change_feed(
        request: Request, _auth: LibraryRead
    ) -> AsyncGenerator[ChangeEventResponse]:
        """Server-sent notices that a scope of a reader's cache has gone stale.

        One connection per authenticated client, for every page it will ever
        show: a per-page subscription would open and close a stream on every
        navigation and lose the notices in between.

        The stream carries no rows. What it says is which read to ask again, in
        the client's own cache vocabulary, so the browser does no interpretation
        and the host keeps one account of every document (ADR-0037).

        Declared as a generator of the event model rather than assembled by
        hand, so the framing, the idle keepalive comment and the no-buffering
        headers are the transport's and the operation appears in OpenAPI as the
        stream it is — which is what makes the generated client able to read it.
        """

        token = _auth.token
        # A stream opened with the API key ends once that key is regenerated.
        opened_with = host_key.value if _auth.kind == "api_key" else None
        checked = monotonic()
        with changes.subscribe() as subscription:
            # A closed subscription is the host shutting down: end the stream
            # from here, which is the one teardown the transport finishes
            # cleanly.
            while not subscription.closed and not await request.is_disconnected():
                events = await subscription.next(CHANGE_FEED_IDLE_SECONDS)
                # A stream outlives the request that authorized it, so a
                # session signed out, revoked or expired since then, or one
                # that may no longer read the library, ends it. Checked before
                # sending, so nothing published after that reaches the reader.
                if opened_with is not None and opened_with != host_key.value:
                    return
                if token is not None and (
                    events or monotonic() - checked >= CHANGE_FEED_IDLE_SECONDS
                ):
                    checked = monotonic()
                    accounts = runtime_of(request).accounts
                    principal = await run_in_threadpool(accounts.principal, token)
                    if principal is None or not principal.allows("library.read"):
                        return
                for event in events:
                    yield ChangeEventResponse.model_validate(change_event_payload(event))

    return router


class ChangeEventResponse(BaseModel):
    """One notice from the change feed: a scope of a reader's cache is stale.

    Deliberately not the changed row. A feed carrying payloads would be a
    second source of truth for a document the client pages, filters and sorts
    through a read model it does not own, and the two would disagree the first
    time either side changed. The client is told what to re-ask, and asks it.

    ``scope`` is the client's own cache vocabulary — ``queue``, ``history``,
    ``overview``, ``library``, ``calendar``, ``target``, ``activity``,
    ``media-kinds`` — so the browser
    invalidates what it was told rather than translating a host table name.

    ``owner`` and ``key`` are the opaque halves of the target a target-scoped
    notice happened to, and are null together on every other scope.
    """

    #: Per-connection-source monotonic counter. A diagnostic, not a cursor:
    #: the feed keeps no history, so there is nothing to resume from.
    seq: int
    scope: str
    owner: str | None
    key: str | None


def change_event_payload(event: ChangeEvent) -> dict[str, object]:
    """One change-feed notice, as the stream writes it.

    The projection carries no row: see :class:`ChangeEventResponse`.
    """

    return {
        "seq": event.seq,
        "scope": event.scope.value,
        "owner": event.owner,
        "key": event.key,
    }
