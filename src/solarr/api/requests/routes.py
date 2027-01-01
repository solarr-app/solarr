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
from collections.abc import Callable, Mapping
from functools import wraps
from typing import Annotated, Any, cast, get_args, get_origin, get_type_hints

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, params, status
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.responses import Response

from solarr.accounts.service import AllowanceChoice, Principal, Unstated
from solarr.api.kernel import (
    MAX_NAME_LENGTH,
    DiscoverBrowse,
    LibraryManage,
    RequestsOwn,
    RequestsRemove,
    RequestsSelf,
    RequestsSubmit,
    RequestsView,
    Runtime,
    RuntimeDep,
    SettingsManage,
    image_response,
    problem,
)
from solarr.api.requests.models import (
    DiscoverRequestableResponse,
    ListedRequestResponse,
    OwnRequestResponse,
    RemainingRequestsResponse,
    RequestablePartItemResponse,
    RequestablePersonResponse,
    RequestableTitleExploreResponse,
    RequestableTitleResponse,
    RequestCandidateResponse,
    RequestDateResponse,
    RequestDefaultsResponse,
    RequestRemovedResponse,
    RequestsEnabledResponse,
)
from solarr.api.requests.payloads import (
    candidate_payload,
    defaults_payload,
    own_requests_payload,
    part_item_payload,
    person_payload,
    request_rows,
    requestable_title_payload,
    title_explore_payload,
    title_fields,
)
from solarr.requests.browsing import SourceUnavailable
from solarr.requests.service import RefusalCode, RequestOverrides, RequestRefused
from solarr_plugin_api import DiscoveryFeed, MetadataIdentifier

#: Bounds on what a requester sends: all of it can reach a source or the log.
MAX_KIND_LENGTH = 32

MAX_KIND_FILTERS = 16

MAX_TERM_LENGTH = 200

MAX_NAMESPACE_LENGTH = 64

MAX_VALUE_LENGTH = 256

MAX_PART_LENGTH = 64

MAX_PARTS = 100

MAX_DISCOVER_PAGE = 50

#: The one sentence for whatever a requester may not learn more about.
_REFUSED = "This could not be requested. Ask your admin."

_REQUESTS_OFF = "Requests are switched off."

_SWITCH_PATH = "/api/v1/requests/enabled"

_Kind = Annotated[str, Field(max_length=MAX_KIND_LENGTH)]

_KindQueryItem = Annotated[str, StringConstraints(min_length=1, max_length=MAX_KIND_LENGTH)]

_Namespace = Annotated[str, Path(max_length=MAX_NAMESPACE_LENGTH)]

_Value = Annotated[str, Path(max_length=MAX_VALUE_LENGTH)]

_KindPath = Annotated[str, Path(max_length=MAX_KIND_LENGTH)]

_PartKeyPath = Annotated[str, Path(max_length=MAX_PART_LENGTH)]

_ItemCodePath = Annotated[str, Path(max_length=MAX_PART_LENGTH)]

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

_ITEM_IMAGE_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {"content": {"image/*": {}}, "description": "A still of the item."},
    404: {"description": "No such title or item, or it has no image."},
    503: {"description": "The source is not available."},
}

_PERSON_IMAGE_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {"content": {"image/*": {}}, "description": "The person portrait."},
    404: {"description": "No such person, or they have no portrait."},
    503: {"description": "The source is not available."},
}


class TitleRequestBody(BaseModel):
    """One title to ask for, by a source's id; ``parts`` for a divided one.

    Placement and add-time override fields are accepted from operators only
    and refused with 403 for requesters.
    """

    model_config = ConfigDict(extra="forbid")

    kind: _Kind
    namespace: str = Field(max_length=MAX_NAMESPACE_LENGTH)
    value: str = Field(max_length=MAX_VALUE_LENGTH)
    parts: list[Annotated[str, StringConstraints(max_length=MAX_PART_LENGTH)]] = Field(
        default_factory=list[str], max_length=MAX_PARTS
    )
    root_folder: str | None = Field(default=None, max_length=MAX_NAME_LENGTH)
    profile: str | None = Field(default=None, max_length=MAX_VALUE_LENGTH)
    minimum_availability: str | None = Field(default=None, max_length=MAX_PART_LENGTH)
    numbering: str | None = Field(default=None, max_length=MAX_PART_LENGTH)


class RequestDefaultsBody(BaseModel):
    """Both choices of one media type, or of one variant of it; null clears the
    one it names."""

    model_config = ConfigDict(extra="forbid")

    kind: str
    root_folder_key: str | None
    profile_key: str | None
    variant: str | None = None


class DefaultAllowanceBody(BaseModel):
    """Host-wide default request allowance for one media type."""

    model_config = ConfigDict(extra="forbid")

    kind: str
    allowed: bool
    #: Null is no limit. Left out, the current host default limit stays.
    weekly_limit: int | None = Field(default_factory=lambda: None)


class DefaultAllowancesBody(BaseModel):
    """Batch update of host-wide default request allowances."""

    model_config = ConfigDict(extra="forbid")

    allowances: list[DefaultAllowanceBody] = Field(min_length=1)


class RequestsEnabledBody(BaseModel):
    """Whether requests are switched on for this host."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool


def _user_id(principal: Principal) -> int:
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


def _auth_dependency(endpoint: Callable[..., Any]) -> Callable[..., Any]:
    hints = get_type_hints(endpoint, include_extras=True)
    for hint in hints.values():
        if get_origin(hint) is Annotated:
            base, *extras = get_args(hint)
            if base is Principal:
                for extra in extras:
                    if isinstance(extra, params.Depends) and extra.dependency is not None:
                        return extra.dependency
    raise TypeError(f"{endpoint!r} must declare a Principal auth dependency")


def _when_requests_enabled(endpoint: Callable[..., Any]) -> Callable[..., Any]:
    """Refuse Requesters while requests are off, after permission checks and before body/query parsing."""

    auth_dep = _auth_dependency(endpoint)

    def _check_enabled(host: RuntimeDep, principal: Principal) -> None:
        if principal.allows("requests.own") and not host.request_switch.enabled():
            raise _requests_off()

    check_sig = inspect.signature(_check_enabled)
    cast(Any, _check_enabled).__signature__ = check_sig.replace(
        parameters=[
            check_sig.parameters["host"],
            check_sig.parameters["principal"].replace(default=Depends(auth_dep)),
        ]
    )

    signature = inspect.signature(endpoint)
    guard = inspect.Parameter(
        "_requests_enabled",
        inspect.Parameter.KEYWORD_ONLY,
        default=Depends(_check_enabled),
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
    """Refuses Requesters on every request route but the switch itself while requests are off."""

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
        principal: DiscoverBrowse,
        host: RuntimeDep,
        feed: DiscoveryFeed = DiscoveryFeed.TRENDING,
        kind: Annotated[
            list[_KindQueryItem] | None, Query(min_length=1, max_length=MAX_KIND_FILTERS)
        ] = None,
        page: Annotated[int, Query(ge=1, le=MAX_DISCOVER_PAGE)] = 1,
    ) -> DiscoverRequestableResponse:
        """Browse one page of a discovery feed across one, several, or ``all`` kinds."""

        try:
            browsed = host.request_browser.browse(
                _user_id(principal), kind or ["all"], feed, page=page
            )
        except LookupError as error:
            raise _not_found(error) from None
        except ValueError as error:
            raise problem(error) from None
        except SourceUnavailable:
            raise _unavailable() from None
        return DiscoverRequestableResponse(
            items=[candidate_payload(host, one) for one in browsed.items],
            has_more=browsed.has_more,
            unsupported_kinds=list(browsed.unsupported_kinds),
            unavailable_kinds=list(browsed.unavailable_kinds),
        )

    @router.get("/api/v1/requests/search", operation_id="searchRequestable")
    def search_requestable(
        principal: DiscoverBrowse,
        host: RuntimeDep,
        kind: Annotated[list[_KindQueryItem], Query(min_length=1, max_length=MAX_KIND_FILTERS)],
        term: Annotated[str, Query(max_length=MAX_TERM_LENGTH)],
    ) -> list[RequestCandidateResponse]:
        """Search one, several, or ``all`` allowed, set-up kinds."""

        try:
            found = host.request_browser.search(_user_id(principal), kind, term)
        except LookupError as error:
            raise _not_found(error) from None
        except ValueError as error:
            raise problem(error) from None
        except SourceUnavailable:
            raise _unavailable() from None
        return [candidate_payload(host, one) for one in found]

    @router.get(
        "/api/v1/requests/titles/{kind}/{namespace}/{value}",
        operation_id="readRequestableTitle",
    )
    def read_requestable_title(
        principal: DiscoverBrowse,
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
        return requestable_title_payload(host, title, namespace, value)

    @router.get(
        "/api/v1/requests/titles/{kind}/{namespace}/{value}/poster",
        operation_id="readRequestablePoster",
        response_class=Response,
        responses=_POSTER_RESPONSES,
    )
    async def read_requestable_poster(
        request: Request,
        principal: DiscoverBrowse,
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
        principal: DiscoverBrowse,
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
        principal: DiscoverBrowse,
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
        return [part_item_payload(item) for item in items]

    @router.get(
        "/api/v1/requests/titles/{kind}/{namespace}/{value}/parts/{part_key}/items/{code}/image",
        operation_id="readRequestablePartItemImage",
        response_class=Response,
        responses=_ITEM_IMAGE_RESPONSES,
    )
    async def read_requestable_part_item_image(
        request: Request,
        principal: DiscoverBrowse,
        host: RuntimeDep,
        kind: _KindPath,
        namespace: _Namespace,
        value: _Value,
        part_key: _PartKeyPath,
        code: _ItemCodePath,
    ) -> Response:
        identifier = _identifier(namespace, value)
        try:
            artwork = await host.request_browser.part_item_image(
                _user_id(principal), kind, identifier, part_key, code
            )
        except LookupError as error:
            raise _not_found(error) from None
        except SourceUnavailable:
            raise _unavailable() from None
        return image_response(artwork, request, cache_control="private")

    @router.get(
        "/api/v1/requests/titles/{kind}/{namespace}/{value}/explore",
        operation_id="exploreRequestableTitle",
    )
    def explore_requestable_title(
        principal: DiscoverBrowse,
        host: RuntimeDep,
        kind: _KindPath,
        namespace: _Namespace,
        value: _Value,
    ) -> RequestableTitleExploreResponse:
        """On-demand cast, crew, collections, recommendations, and external facts."""

        identifier = _identifier(namespace, value)
        try:
            explored = host.request_browser.explore(_user_id(principal), kind, identifier)
        except LookupError as error:
            raise _not_found(error) from None
        except SourceUnavailable:
            raise _unavailable() from None
        return title_explore_payload(host, explored)

    @router.get(
        "/api/v1/requests/people/{namespace}/{value}",
        operation_id="readRequestablePerson",
    )
    def read_requestable_person(
        principal: DiscoverBrowse,
        host: RuntimeDep,
        namespace: _Namespace,
        value: _Value,
    ) -> RequestablePersonResponse:
        """One person's biography and credits filtered to allowed media kinds."""

        identifier = _identifier(namespace, value)
        try:
            person = host.request_browser.person(_user_id(principal), identifier)
        except LookupError as error:
            raise _not_found(error) from None
        except SourceUnavailable:
            raise _unavailable() from None
        return person_payload(host, person)

    @router.get(
        "/api/v1/requests/people/{namespace}/{value}/image",
        operation_id="readRequestablePersonImage",
        response_class=Response,
        responses=_PERSON_IMAGE_RESPONSES,
    )
    async def read_requestable_person_image(
        request: Request,
        principal: DiscoverBrowse,
        host: RuntimeDep,
        namespace: _Namespace,
        value: _Value,
    ) -> Response:
        identifier = _identifier(namespace, value)
        try:
            artwork = await host.request_browser.person_image(_user_id(principal), identifier)
        except LookupError as error:
            raise _not_found(error) from None
        except SourceUnavailable:
            raise _unavailable() from None
        return image_response(artwork, request, cache_control="private")

    @router.post("/api/v1/requests", operation_id="requestTitle")
    def request_title(
        body: TitleRequestBody, principal: RequestsSubmit, host: RuntimeDep
    ) -> list[OwnRequestResponse]:
        """Ask for a title; one row per part asked for, the ones held before included."""

        identifier = _identifier(body.namespace, body.value)
        # A request comes from a signed-in browser only.
        assert principal.token is not None
        try:
            rows = host.title_requests.request(
                principal.token,
                body.kind,
                identifier,
                body.parts,
                overrides=RequestOverrides(
                    root_folder=body.root_folder,
                    profile=body.profile,
                    minimum_availability=body.minimum_availability,
                    numbering=body.numbering,
                ),
            )
        except PermissionError as error:
            raise HTTPException(status.HTTP_403_FORBIDDEN, str(error)) from None
        except ValueError as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
        except RequestRefused as refusal:
            raise _refusal(host, body.kind, refusal) from None
        return own_requests_payload(host, rows)

    @router.delete(
        "/api/v1/requests/{request_id}",
        operation_id="removeRequest",
    )
    def remove_request(
        request_id: Annotated[int, Path(ge=1)],
        principal: RequestsRemove,
        host: RuntimeDep,
    ) -> RequestRemovedResponse:
        """Remove one active request without changing the library or refunding limits."""

        try:
            removed = host.title_requests.remove(
                request_id,
                token=principal.token,
                allow_any=principal.allows("requests.view"),
            )
        except RequestRefused as refusal:
            if refusal.code == "requests_off":
                raise _requests_off() from None
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                {"code": refusal.code, "message": _REFUSED},
            ) from None
        except LookupError as error:
            raise _not_found(error) from None
        return RequestRemovedResponse(id=removed.id, removed=True)

    @router.get("/api/v1/requests/mine", operation_id="listMyRequests")
    def list_my_requests(principal: RequestsSelf, host: RuntimeDep) -> list[OwnRequestResponse]:
        return own_requests_payload(host, host.requests.of_user(_user_id(principal)))

    @router.get("/api/v1/requests/remaining", operation_id="readRemainingRequests")
    def read_remaining_requests(
        principal: DiscoverBrowse, host: RuntimeDep
    ) -> list[RemainingRequestsResponse]:
        return [
            RemainingRequestsResponse(
                kind=one.kind,
                set_up=one.set_up,
                weekly_limit=one.weekly_limit,
                left=one.left,
                can_request=one.can_request,
                cover_aspect=host.media_types.cover_aspect_for_kind(one.kind),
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
                **title_fields(entry.request),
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
        rows = request_rows(host, [request for request, _ in everyone])
        return [
            ListedRequestResponse(
                **rows[request.id],
                username=username,
                owner=None if request.target is None else request.target.owner,
                key=None if request.target is None else request.target.key,
            )
            for request, username in everyone
            if request.id in rows
        ]

    @router.get("/api/v1/requests/defaults", operation_id="readRequestDefaults")
    def read_request_defaults(
        _auth: LibraryManage, host: RuntimeDep
    ) -> list[RequestDefaultsResponse]:
        return defaults_payload(host)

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
        return defaults_payload(host)

    @router.put(
        "/api/v1/requests/default-allowances",
        operation_id="updateRequestDefaultAllowances",
    )
    def update_request_default_allowances(
        body: DefaultAllowancesBody, _auth: SettingsManage, host: RuntimeDep
    ) -> list[RequestDefaultsResponse]:
        """Atomically update host-wide default allowances inherited by requesters (ADR-0102)."""

        choices = [
            AllowanceChoice(
                entry.kind,
                entry.allowed,
                entry.weekly_limit if "weekly_limit" in entry.model_fields_set else Unstated.LIMIT,
            )
            for entry in body.allowances
        ]
        try:
            host.allowance_defaults.set(choices)
        except (LookupError, ValueError) as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
        return defaults_payload(host)

    return router
