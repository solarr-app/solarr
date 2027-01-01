"""The server-sent change feed."""

from __future__ import annotations

import copy
from collections.abc import AsyncGenerator, Callable, Coroutine, Mapping
from contextlib import aclosing, suppress
from time import monotonic
from typing import Any, override

import anyio
import anyio.lowlevel
from fastapi import APIRouter, Request, Response
from fastapi.routing import (
    APIRoute,
    _effective_route_context_var,
    get_request_handler,
)
from fastapi.sse import KEEPALIVE_COMMENT, EventSourceResponse, format_sse_event
from pydantic import BaseModel
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse
from starlette.types import Send

from solarr.api.kernel import LibraryRead, runtime_of
from solarr.changefeed import ChangeEvent, ChangeFeed
from solarr.host import HostApiKey

#: How long the change feed waits for a notice before sending an idle keepalive
#: comment and checking whether the connection or credential has ended.
CHANGE_FEED_IDLE_SECONDS = 15.0


class _ChangeFeedResponse(StreamingResponse):
    """SSE response that cancels its producer before closing its receive stream.

    FastAPI 0.168.5's built-in ``EventSourceResponse`` handler pushes
    ``receive_stream.aclose`` onto the request ``AsyncExitStack`` *after*
    entering ``_sse_producer_cm()``, so LIFO teardown on client disconnect
    closes the receive stream while the producer/keepalive task group is still
    sending into it, raising ``ExceptionGroup(anyio.BrokenResourceError)``.
    """

    media_type = "text/event-stream"

    def __init__(
        self,
        events: AsyncGenerator[ChangeEventResponse],
        *,
        status_code: int = 200,
        headers: Mapping[str, str] | None = None,
        background: BackgroundTask | None = None,
    ) -> None:
        merged = {
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            **(dict(headers) if headers is not None else {}),
        }
        super().__init__(
            content=iter(()),
            status_code=status_code,
            headers=merged,
            media_type=self.media_type,
            background=background,
        )
        self._events = events

    @override
    async def stream_response(self, send: Send) -> None:
        try:
            await send(
                {
                    "type": "http.response.start",
                    "status": self.status_code,
                    "headers": self.raw_headers,
                }
            )
        except OSError:
            await self._events.aclose()
            return
        send_stream, receive_stream = anyio.create_memory_object_stream[bytes](max_buffer_size=1)

        async def _producer() -> None:
            async with send_stream, aclosing(self._events):
                async for item in self._events:
                    await send_stream.send(format_sse_event(data_str=item.model_dump_json()))

        # Enter ``receive_stream`` outside the task group so teardown cancels
        # and joins ``_producer`` before closing the receive end. Catch OSError
        # only at the ASGI ``send`` boundary so ASGI 2.4+ client disconnects do
        # not escape wrapped in a TaskGroup ExceptionGroup while genuine
        # producer errors still propagate.
        disconnected = False
        async with receive_stream, anyio.create_task_group() as tg:
            tg.start_soon(_producer)
            try:
                while True:
                    try:
                        with anyio.fail_after(CHANGE_FEED_IDLE_SECONDS):
                            chunk = await receive_stream.receive()
                    except TimeoutError:
                        chunk = KEEPALIVE_COMMENT
                    except anyio.EndOfStream:
                        break
                    try:
                        await send({"type": "http.response.body", "body": chunk, "more_body": True})
                    except OSError:
                        disconnected = True
                        break
                    await anyio.lowlevel.checkpoint()
            finally:
                tg.cancel_scope.cancel()

        if not disconnected:
            with suppress(OSError):
                await send({"type": "http.response.body", "body": b"", "more_body": False})


class _ChangeFeedRoute(APIRoute):
    """Keep ``EventSourceResponse`` for OpenAPI while streaming safely at runtime."""

    @override
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        route: Any = self
        effective_context = _effective_route_context_var.get()
        if effective_context is not None and effective_context.original_route is self:
            route = effective_context

        dependant = copy.copy(route.dependant)
        response_param = dependant.response_param_name or "_solarr_dependency_response"
        original_has_response = dependant.response_param_name is not None
        dependant.response_param_name = response_param

        async def endpoint(**values: Any) -> Response:
            dependency_response = (
                values[response_param] if original_has_response else values.pop(response_param)
            )
            response = _ChangeFeedResponse(self.endpoint(**values))
            if isinstance(dependency_response, Response):
                if dependency_response.status_code is not None:
                    response.status_code = dependency_response.status_code
                response.headers.raw.extend(dependency_response.headers.raw)
            return response

        dependant.call = endpoint
        return get_request_handler(
            dependant=dependant,
            body_field=route.body_field,
            status_code=route.status_code,
            response_class=_ChangeFeedResponse,
            dependency_overrides_provider=route.dependency_overrides_provider,
            embed_body_fields=route._embed_body_fields,
            strict_content_type=route.strict_content_type,
            form_limits=self.form_limits,
        )


def build_router(*, changes: ChangeFeed, host_key: HostApiKey) -> APIRouter:
    router = APIRouter(route_class=_ChangeFeedRoute)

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
