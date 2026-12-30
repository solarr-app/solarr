"""Asking for titles, following what was asked, and the admin's side of it.

A requester may not see the library, so these answers have models of their own
and none of them is the library's with fields blanked. Titles are named by the
ids of their sources, never by owner and key; of a title they did not ask for
only its availability is told; and a refusal is its code and a fixed sentence:
the reason is in the log (issue #106).
"""

from __future__ import annotations

import datetime as dt
import inspect
import re
from collections.abc import Callable, Mapping, Sequence
from functools import wraps
from typing import Annotated, Any, Literal, cast

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.responses import Response

from solarr.api.kernel import (
    RequestsOwn,
    RequestsView,
    Runtime,
    RuntimeDep,
    SettingsManage,
    image_response,
    problem,
)
from solarr.library.artwork import poster_url_of
from solarr.library.readmodel import first_rating
from solarr.media import ItemGroup
from solarr.media.presentation import credits_for_role
from solarr.requests.browsing import FoundTitle, SourceUnavailable
from solarr.requests.service import RefusalCode, RequestRefused
from solarr.requests.status import Holding, RequestState, RequestStatus
from solarr.storage.requests import TitleRequest
from solarr_plugin_api import DiscoveryFeed, MetadataIdentifier, MetadataResult

#: Bounds on what a requester sends: all of it can reach a source or the log.
MAX_KIND_LENGTH = 32
MAX_TERM_LENGTH = 200
MAX_NAMESPACE_LENGTH = 64
MAX_VALUE_LENGTH = 256
MAX_PART_LENGTH = 64
MAX_PARTS = 100
MAX_DISCOVER_PAGE = 50

_YOUTUBE_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")

#: The one sentence for whatever a requester may not learn more about.
_REFUSED = "This could not be requested. Ask your admin."
_REQUESTS_OFF = "Requests are switched off."
_SWITCH_PATH = "/api/v1/requests/enabled"

_Kind = Annotated[str, Field(max_length=MAX_KIND_LENGTH)]
_Namespace = Annotated[str, Path(max_length=MAX_NAMESPACE_LENGTH)]
_Value = Annotated[str, Path(max_length=MAX_VALUE_LENGTH)]
_KindPath = Annotated[str, Path(max_length=MAX_KIND_LENGTH)]
_PartKeyPath = Annotated[str, Path(max_length=MAX_PART_LENGTH)]

_POSTER_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {"content": {"image/*": {}}, "description": "The cover art."},
    404: {"description": "No such title, or it has no cover art."},
    503: {"description": "The source is not available."},
}

_BACKDROP_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {"content": {"image/*": {}}, "description": "The backdrop art."},
    404: {"description": "No such title, or it has no backdrop art."},
    503: {"description": "The source is not available."},
}


class TitleRequestBody(BaseModel):
    """One title to ask for, by a source's id; ``parts`` for a divided one."""

    model_config = ConfigDict(extra="forbid")

    kind: _Kind
    namespace: str = Field(max_length=MAX_NAMESPACE_LENGTH)
    value: str = Field(max_length=MAX_VALUE_LENGTH)
    parts: list[Annotated[str, StringConstraints(max_length=MAX_PART_LENGTH)]] = Field(
        default_factory=list[str], max_length=MAX_PARTS
    )


class OwnRequestResponse(BaseModel):
    """One requested title, or one part of it, and what became of it."""

    id: int
    kind: str
    #: The first stored id, which opens the title's page.
    namespace: str
    value: str
    title: str
    year: int | None
    part: str | None
    part_label: str | None
    requested_at: dt.datetime
    status: RequestStatus
    #: Available, and listed items are still to come.
    so_far: bool
    files: int
    items: int
    #: With ``not_out_yet``, when known.
    expected: dt.date | None


class ListedRequestResponse(OwnRequestResponse):
    """A request as an admin reads it."""

    username: str
    #: The library title; null once it was removed.
    owner: str | None
    key: str | None


class RequestHoldingResponse(BaseModel):
    """How much of a title, or of one part of it, is already there."""

    status: Literal["available", "partly_available"]
    #: Available, and listed items are still to come.
    so_far: bool
    files: int
    items: int


class RequestCandidateResponse(BaseModel):
    kind: str
    namespace: str
    value: str
    title: str
    year: int | None
    original_title: str
    overview: str
    authors: list[str]
    narrators: list[str]
    abridged: bool | None
    rating: float | None
    #: The poster route serves it; a source's address is not sent (ADR-0038).
    has_poster: bool
    #: The backdrop route serves it; a source's address is not sent (ADR-0038).
    has_backdrop: bool
    #: Null: no mark.
    holding: RequestHoldingResponse | None
    #: Rolled-up status of the reader's active requests for this title.
    request_status: RequestStatus | None


class DiscoverRequestableResponse(BaseModel):
    items: list[RequestCandidateResponse]
    has_more: bool
    unsupported_kinds: list[str]
    unavailable_kinds: list[str]


class RequestablePartResponse(BaseModel):
    key: str
    kind: str
    number: int | None
    label: str
    holding: RequestHoldingResponse | None


class RequestablePartItemResponse(BaseModel):
    code: str
    number: int
    title: str
    air_date: dt.date | None
    runtime_minutes: int | None
    overview: str


class RequestableTitleResponse(BaseModel):
    kind: str
    namespace: str
    value: str
    title: str
    year: int | None
    overview: str
    genres: list[str]
    runtime_minutes: int | None
    rating: float | None
    rating_votes: int | None
    authors: list[str]
    narrators: list[str]
    abridged: bool | None
    publisher: str | None
    studio: str | None
    network: str | None
    certification: str | None
    status: str | None
    collection_title: str | None
    #: Its place in the collection, in the source's words (``3``, ``1-3``).
    collection_position: str | None
    theatrical_release: dt.date | None
    digital_release: dt.date | None
    physical_release: dt.date | None
    #: Strictly validated 11-character YouTube video key, or null.
    trailer_id: str | None
    requestable: bool
    has_poster: bool
    has_backdrop: bool
    #: Null for a title that is requested as a whole.
    parts: list[RequestablePartResponse] | None
    #: The reader's own.
    requests: list[OwnRequestResponse]
    #: Null: no mark.
    holding: RequestHoldingResponse | None


class RemainingRequestsResponse(BaseModel):
    kind: str
    set_up: bool
    #: Null is no limit.
    weekly_limit: int | None
    left: int | None


class RequestDateResponse(BaseModel):
    kind: str
    namespace: str
    value: str
    title: str
    year: int | None
    part: str | None
    part_label: str | None
    date: dt.date
    #: The item in its module's words, for a divided title.
    label: str | None
    available: bool


class NewRequesterResponse(BaseModel):
    """What an account that becomes a requester may ask for of one media type."""

    allowed: bool
    #: Null is no limit.
    weekly_limit: int | None


class RequestVariantDefaultsResponse(BaseModel):
    """The folder and profile of one variant of a media type, as saved; null
    takes the type's own."""

    variant: str
    root_folder_key: str | None
    profile_key: str | None


class RequestDefaultsResponse(BaseModel):
    """What titles requested of one media type are added with, and what a new
    requester starts with."""

    kind: str
    #: As saved, whether or not they still exist.
    root_folder_key: str | None
    profile_key: str | None
    set_up: bool
    new_requester: NewRequesterResponse
    variants: list[RequestVariantDefaultsResponse]


class RequestDefaultsBody(BaseModel):
    """Both choices of one media type, or of one variant of it; null clears the
    one it names."""

    model_config = ConfigDict(extra="forbid")

    kind: str
    root_folder_key: str | None
    profile_key: str | None
    variant: str | None = None


class RequestsEnabledBody(BaseModel):
    """Whether requests are switched on for this host."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool


class RequestsEnabledResponse(BaseModel):
    enabled: bool


def _user_id(principal: RequestsOwn) -> int:
    # The requirement admits accounts only.
    assert principal.account is not None
    return principal.account.id


def _identifier(namespace: str, value: str) -> MetadataIdentifier:
    try:
        return MetadataIdentifier(namespace, value)
    except ValueError as error:
        raise problem(error) from None


def _not_found(error: LookupError) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, str(error))


def _unavailable() -> HTTPException:
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, {"code": "source_unavailable"})


def _requests_off() -> HTTPException:
    return HTTPException(
        status.HTTP_403_FORBIDDEN, {"code": "requests_off", "message": _REQUESTS_OFF}
    )


def _require_requests_enabled(host: RuntimeDep) -> None:
    if not host.request_switch.enabled():
        raise _requests_off()


def _when_requests_enabled(endpoint: Callable[..., Any]) -> Callable[..., Any]:
    """Run the enabled check after the route's permission check, before body/query parsing."""

    signature = inspect.signature(endpoint)
    guard = inspect.Parameter(
        "_requests_enabled",
        inspect.Parameter.KEYWORD_ONLY,
        default=Depends(_require_requests_enabled),
    )
    new_signature = signature.replace(parameters=[*signature.parameters.values(), guard])
    if inspect.iscoroutinefunction(endpoint):

        @wraps(endpoint)
        async def wrapped(*args: Any, _requests_enabled: None = None, **kwargs: Any) -> Any:
            del _requests_enabled
            return await endpoint(*args, **kwargs)

    else:

        @wraps(endpoint)
        def wrapped(*args: Any, _requests_enabled: None = None, **kwargs: Any) -> Any:
            del _requests_enabled
            return endpoint(*args, **kwargs)

    cast(Any, wrapped).__signature__ = new_signature
    return wrapped


class _RequestsRoute(APIRoute):
    """Refuses every request route but the switch itself while requests are off."""

    def __init__(self, path: str, endpoint: Callable[..., Any], **kwargs: Any) -> None:
        if path != _SWITCH_PATH:
            endpoint = _when_requests_enabled(endpoint)
        super().__init__(path, endpoint, **kwargs)


def _refusal(host: Runtime, kind: str, refusal: RequestRefused) -> HTTPException:
    if refusal.code == "requests_off":
        return _requests_off()
    messages: Mapping[RefusalCode, str] = {
        "not_requestable": _REFUSED,
        "kind_not_allowed": _REFUSED,
        "limit_reached": "This is over your weekly limit.",
        "not_set_up": "{} requests are not set up yet. Ask your admin.",
        "already_available": "This is already available.",
    }
    message = messages[refusal.code]
    if refusal.code == "not_set_up":
        # Only a media type the host has gets as far as its defaults.
        message = message.format(host.media_types.of_kind(kind).request_word)
    detail: dict[str, object] = {"code": refusal.code, "message": message}
    if refusal.left is not None:
        detail["left"] = refusal.left
    return HTTPException(status.HTTP_409_CONFLICT, detail)


def _title_fields(request: TitleRequest) -> dict[str, Any]:
    """What names a requested title, or one part of it."""

    identifier = request.identifiers[0]
    return {
        "kind": request.kind,
        "namespace": identifier.namespace,
        "value": identifier.value,
        "title": request.title,
        "year": request.year,
        "part": request.part,
        "part_label": request.part_label,
    }


def _own_fields(request: TitleRequest, state: RequestState) -> dict[str, Any]:
    return {
        **_title_fields(request),
        "id": request.id,
        "requested_at": request.requested_at,
        "status": state.status,
        "so_far": state.so_far,
        "files": state.files,
        "items": state.items,
        "expected": state.expected,
    }


def _own(host: Runtime, requests: Sequence[TitleRequest]) -> list[OwnRequestResponse]:
    states = host.request_status.of(requests)
    # A media type that is off has no state, and its requests are not shown.
    return [
        OwnRequestResponse(**_own_fields(request, states[request.id]))
        for request in requests
        if request.id in states
    ]


def _holding(holding: Holding | None) -> RequestHoldingResponse | None:
    if holding is None:
        return None
    return RequestHoldingResponse(
        status=holding.status, so_far=holding.so_far, files=holding.files, items=holding.items
    )


def _valid_trailer_id(value: str) -> str | None:
    return value if _YOUTUBE_VIDEO_ID.fullmatch(value) else None


def _first_rating_votes(metadata: MetadataResult) -> int | None:
    if first_rating(metadata) is None or not metadata.ratings:
        return None
    votes = metadata.ratings[0].votes
    return votes if votes > 0 else None


def _candidate(result: FoundTitle) -> RequestCandidateResponse:
    found = result.candidate
    return RequestCandidateResponse(
        kind=found.kind.value,
        namespace=found.identifier.namespace,
        value=found.identifier.value,
        title=found.title,
        year=found.year,
        original_title=found.original_title,
        overview=found.overview,
        authors=list(found.authors),
        narrators=list(found.narrators),
        abridged=found.abridged,
        rating=found.rating,
        has_poster=bool(found.poster_url),
        has_backdrop=bool(found.backdrop_url),
        holding=_holding(result.holding),
        request_status=result.request_status,
    )


def _part(group: ItemGroup, holding: Holding | None) -> RequestablePartResponse:
    return RequestablePartResponse(
        key=group.key,
        kind=group.kind,
        number=group.number,
        label=group.label,
        holding=_holding(holding),
    )


def _defaults(host: Runtime) -> list[RequestDefaultsResponse]:
    settings = host.title_requests.defaults
    stored = settings.stored()
    answer: list[RequestDefaultsResponse] = []
    for descriptor in host.media_types.descriptors:
        if not host.media_types.enabled(descriptor.owner):
            continue
        kind = descriptor.metadata_kind.value
        folder, profile = stored[kind]
        answer.append(
            RequestDefaultsResponse(
                kind=kind,
                root_folder_key=folder,
                profile_key=profile,
                set_up=settings.get(kind) is not None,
                new_requester=NewRequesterResponse(
                    allowed=descriptor.request_default.allowed,
                    weekly_limit=descriptor.request_default.weekly_limit,
                ),
                variants=[
                    RequestVariantDefaultsResponse(
                        variant=variant, root_folder_key=own_folder, profile_key=own_profile
                    )
                    for variant, (own_folder, own_profile) in settings.variants(kind).items()
                ],
            )
        )
    return answer


def build_router() -> APIRouter:
    router = APIRouter(route_class=_RequestsRoute)

    @router.get(_SWITCH_PATH, operation_id="readRequestsEnabled")
    def read_requests_enabled(_auth: SettingsManage, host: RuntimeDep) -> RequestsEnabledResponse:
        """Whether requests are switched on for this host."""

        return RequestsEnabledResponse(enabled=host.request_switch.enabled())

    @router.put(_SWITCH_PATH, operation_id="updateRequestsEnabled")
    def update_requests_enabled(
        body: RequestsEnabledBody, _auth: SettingsManage, host: RuntimeDep
    ) -> RequestsEnabledResponse:
        """Switch requests on or off; turning them off hides them and deletes nothing."""

        host.request_switch.set_enabled(body.enabled)
        return RequestsEnabledResponse(enabled=host.request_switch.enabled())

    @router.get("/api/v1/requests/discover", operation_id="discoverRequestable")
    def discover_requestable(
        principal: RequestsOwn,
        host: RuntimeDep,
        feed: DiscoveryFeed = DiscoveryFeed.TRENDING,
        kind: Annotated[str, Query(max_length=MAX_KIND_LENGTH)] = "all",
        page: Annotated[int, Query(ge=1, le=MAX_DISCOVER_PAGE)] = 1,
    ) -> DiscoverRequestableResponse:
        """Browse one page of a discovery feed across allowed, set-up kinds (or ``all``)."""

        try:
            browsed = host.request_browser.browse(_user_id(principal), kind, feed, page=page)
        except LookupError as error:
            raise _not_found(error) from None
        except ValueError as error:
            raise problem(error) from None
        except SourceUnavailable:
            raise _unavailable() from None
        return DiscoverRequestableResponse(
            items=[_candidate(one) for one in browsed.items],
            has_more=browsed.has_more,
            unsupported_kinds=list(browsed.unsupported_kinds),
            unavailable_kinds=list(browsed.unavailable_kinds),
        )

    @router.get("/api/v1/requests/search", operation_id="searchRequestable")
    def search_requestable(
        principal: RequestsOwn,
        host: RuntimeDep,
        kind: Annotated[str, Query(max_length=MAX_KIND_LENGTH)],
        term: Annotated[str, Query(max_length=MAX_TERM_LENGTH)],
    ) -> list[RequestCandidateResponse]:
        """Search one allowed kind, or ``all`` allowed, set-up kinds."""

        try:
            found = host.request_browser.search(_user_id(principal), kind, term)
        except LookupError as error:
            raise _not_found(error) from None
        except ValueError as error:
            raise problem(error) from None
        except SourceUnavailable:
            raise _unavailable() from None
        return [_candidate(one) for one in found]

    @router.get(
        "/api/v1/requests/titles/{kind}/{namespace}/{value}",
        operation_id="readRequestableTitle",
    )
    def read_requestable_title(
        principal: RequestsOwn,
        host: RuntimeDep,
        kind: _KindPath,
        namespace: _Namespace,
        value: _Value,
    ) -> RequestableTitleResponse:
        identifier = _identifier(namespace, value)
        try:
            title = host.request_browser.title(_user_id(principal), kind, identifier)
        except LookupError as error:
            raise _not_found(error) from None
        except SourceUnavailable:
            raise _unavailable() from None
        metadata = title.metadata
        return RequestableTitleResponse(
            kind=title.kind,
            namespace=namespace,
            value=value,
            title=metadata.title,
            year=metadata.year,
            overview=metadata.overview,
            genres=list(metadata.genres),
            runtime_minutes=metadata.runtime_minutes,
            rating=first_rating(metadata),
            rating_votes=_first_rating_votes(metadata),
            authors=list(credits_for_role(metadata, "author")),
            narrators=list(credits_for_role(metadata, "narrator")),
            abridged=metadata.abridged,
            publisher=metadata.publisher or None,
            studio=metadata.studio or None,
            network=metadata.network or None,
            certification=metadata.certification or None,
            status=metadata.status or None,
            collection_title=None if metadata.collection is None else metadata.collection.title,
            collection_position=None
            if metadata.collection is None
            else metadata.collection.position or None,
            theatrical_release=metadata.theatrical_release,
            digital_release=metadata.digital_release,
            physical_release=metadata.physical_release,
            trailer_id=_valid_trailer_id(metadata.trailer_id),
            requestable=title.requestable,
            has_poster=bool(poster_url_of(metadata)),
            has_backdrop=title.has_backdrop,
            parts=None
            if title.parts is None
            else [_part(group, title.part_holdings.get(group.key)) for group in title.parts],
            requests=_own(host, title.requests),
            holding=_holding(title.holding),
        )

    @router.get(
        "/api/v1/requests/titles/{kind}/{namespace}/{value}/poster",
        operation_id="readRequestablePoster",
        response_class=Response,
        responses=_POSTER_RESPONSES,
    )
    async def read_requestable_poster(
        request: Request,
        principal: RequestsOwn,
        host: RuntimeDep,
        kind: _KindPath,
        namespace: _Namespace,
        value: _Value,
    ) -> Response:
        identifier = _identifier(namespace, value)
        try:
            artwork = await host.request_browser.poster(_user_id(principal), kind, identifier)
        except LookupError as error:
            raise _not_found(error) from None
        except SourceUnavailable:
            raise _unavailable() from None
        return image_response(artwork, request, cache_control="private")

    @router.get(
        "/api/v1/requests/titles/{kind}/{namespace}/{value}/backdrop",
        operation_id="readRequestableBackdrop",
        response_class=Response,
        responses=_BACKDROP_RESPONSES,
    )
    async def read_requestable_backdrop(
        request: Request,
        principal: RequestsOwn,
        host: RuntimeDep,
        kind: _KindPath,
        namespace: _Namespace,
        value: _Value,
    ) -> Response:
        identifier = _identifier(namespace, value)
        try:
            artwork = await host.request_browser.backdrop(_user_id(principal), kind, identifier)
        except LookupError as error:
            raise _not_found(error) from None
        except SourceUnavailable:
            raise _unavailable() from None
        return image_response(artwork, request, cache_control="private")

    @router.get(
        "/api/v1/requests/titles/{kind}/{namespace}/{value}/parts/{part_key}/items",
        operation_id="listRequestablePartItems",
    )
    def list_requestable_part_items(
        principal: RequestsOwn,
        host: RuntimeDep,
        kind: _KindPath,
        namespace: _Namespace,
        value: _Value,
        part_key: _PartKeyPath,
    ) -> list[RequestablePartItemResponse]:
        """Items inside one requestable part, fetched on demand."""

        identifier = _identifier(namespace, value)
        try:
            items = host.request_browser.part_items(_user_id(principal), kind, identifier, part_key)
        except LookupError as error:
            raise _not_found(error) from None
        except SourceUnavailable:
            raise _unavailable() from None
        return [
            RequestablePartItemResponse(
                code=item.code,
                number=item.number,
                title=item.title,
                air_date=item.air_date,
                runtime_minutes=item.runtime_minutes,
                overview=item.overview,
            )
            for item in items
        ]

    @router.post("/api/v1/requests", operation_id="requestTitle")
    def request_title(
        body: TitleRequestBody, principal: RequestsOwn, host: RuntimeDep
    ) -> list[OwnRequestResponse]:
        """Ask for a title; one row per part asked for, the ones held before included."""

        identifier = _identifier(body.namespace, body.value)
        # A request comes from a signed-in browser only.
        assert principal.token is not None
        try:
            rows = host.title_requests.request(principal.token, body.kind, identifier, body.parts)
        except RequestRefused as refusal:
            raise _refusal(host, body.kind, refusal) from None
        return _own(host, rows)

    @router.get("/api/v1/requests/mine", operation_id="listMyRequests")
    def list_my_requests(principal: RequestsOwn, host: RuntimeDep) -> list[OwnRequestResponse]:
        return _own(host, host.requests.of_user(_user_id(principal)))

    @router.get("/api/v1/requests/remaining", operation_id="readRemainingRequests")
    def read_remaining_requests(
        principal: RequestsOwn, host: RuntimeDep
    ) -> list[RemainingRequestsResponse]:
        return [
            RemainingRequestsResponse(
                kind=one.kind, set_up=one.set_up, weekly_limit=one.weekly_limit, left=one.left
            )
            for one in host.title_requests.remaining(_user_id(principal))
        ]

    @router.get("/api/v1/requests/calendar", operation_id="listMyRequestDates")
    def list_my_request_dates(
        principal: RequestsOwn, host: RuntimeDep, start: dt.date, end: dt.date
    ) -> list[RequestDateResponse]:
        """The dates of the reader's requests inside an inclusive window."""

        try:
            entries = host.request_status.calendar(_user_id(principal), start, end)
        except ValueError as error:
            raise problem(error) from None
        return [
            RequestDateResponse(
                **_title_fields(entry.request),
                date=entry.on,
                label=entry.label,
                available=entry.available,
            )
            for entry in entries
        ]

    @router.get("/api/v1/requests", operation_id="listRequests")
    def list_requests(_auth: RequestsView, host: RuntimeDep) -> list[ListedRequestResponse]:
        """Everyone's requests, newest first."""

        everyone = host.requests.everyone()
        states = host.request_status.of([request for request, _ in everyone])
        return [
            ListedRequestResponse(
                **_own_fields(request, states[request.id]),
                username=username,
                owner=None if request.target is None else request.target.owner,
                key=None if request.target is None else request.target.key,
            )
            for request, username in everyone
            if request.id in states
        ]

    @router.get("/api/v1/requests/defaults", operation_id="readRequestDefaults")
    def read_request_defaults(
        _auth: SettingsManage, host: RuntimeDep
    ) -> list[RequestDefaultsResponse]:
        return _defaults(host)

    @router.put("/api/v1/requests/defaults", operation_id="updateRequestDefaults")
    def update_request_defaults(
        body: RequestDefaultsBody, _auth: SettingsManage, host: RuntimeDep
    ) -> list[RequestDefaultsResponse]:
        try:
            host.writes.run(
                lambda: host.title_requests.defaults.set(
                    body.kind,
                    root_folder_key=body.root_folder_key,
                    profile_key=body.profile_key,
                    variant=body.variant,
                )
            )
        except (LookupError, ValueError) as error:
            # An unknown media type, variant, folder or profile is a mistake in the body.
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
        return _defaults(host)

    return router
