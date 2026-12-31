from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.discover_requestable_response import DiscoverRequestableResponse
from ...models.discovery_feed import DiscoveryFeed, check_discovery_feed
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    feed: DiscoveryFeed | Unset = UNSET,
    kind: list[str] | None | Unset = UNSET,
    page: int | Unset = 1,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    json_feed: str | Unset = UNSET
    if not isinstance(feed, Unset):
        json_feed = feed

    params["feed"] = json_feed

    json_kind: list[str] | None | Unset
    if isinstance(kind, Unset):
        json_kind = UNSET
    elif isinstance(kind, list):
        json_kind = kind

    else:
        json_kind = kind
    params["kind"] = json_kind

    params["page"] = page

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/requests/discover",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> DiscoverRequestableResponse | HTTPValidationError | Problem | Problem | None:
    if response.status_code == 200:
        response_200 = DiscoverRequestableResponse.from_dict(response.json())

        return response_200

    if response.status_code == 401:
        response_401 = Problem.from_dict(response.json())

        return response_401

    if response.status_code == 403:
        response_403 = Problem.from_dict(response.json())

        return response_403

    if response.status_code == 404:
        response_404 = Problem.from_dict(response.json())

        return response_404

    if response.status_code == 409:
        response_409 = Problem.from_dict(response.json())

        return response_409

    if response.status_code == 422:

        def _parse_response_422(data: object) -> HTTPValidationError | Problem:
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                response_422_type_0 = HTTPValidationError.from_dict(data)

                return response_422_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            if not isinstance(data, dict):
                raise TypeError()
            response_422_type_1 = Problem.from_dict(data)

            return response_422_type_1

        response_422 = _parse_response_422(response.json())

        return response_422

    if response.status_code == 503:
        response_503 = Problem.from_dict(response.json())

        return response_503

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[DiscoverRequestableResponse | HTTPValidationError | Problem | Problem]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    feed: DiscoveryFeed | Unset = UNSET,
    kind: list[str] | None | Unset = UNSET,
    page: int | Unset = 1,
) -> Response[DiscoverRequestableResponse | HTTPValidationError | Problem | Problem]:
    """Discover Requestable

     Browse one page of a discovery feed across one, several, or ``all`` kinds.

    Args:
        feed (DiscoveryFeed | Unset): Named discovery feeds a metadata provider can browse.
        kind (list[str] | None | Unset):
        page (int | Unset):  Default: 1.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[DiscoverRequestableResponse | HTTPValidationError | Problem | Problem]
    """

    kwargs = _get_kwargs(
        feed=feed,
        kind=kind,
        page=page,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
    feed: DiscoveryFeed | Unset = UNSET,
    kind: list[str] | None | Unset = UNSET,
    page: int | Unset = 1,
) -> DiscoverRequestableResponse | HTTPValidationError | Problem | Problem | None:
    """Discover Requestable

     Browse one page of a discovery feed across one, several, or ``all`` kinds.

    Args:
        feed (DiscoveryFeed | Unset): Named discovery feeds a metadata provider can browse.
        kind (list[str] | None | Unset):
        page (int | Unset):  Default: 1.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        DiscoverRequestableResponse | HTTPValidationError | Problem | Problem
    """

    return sync_detailed(
        client=client,
        feed=feed,
        kind=kind,
        page=page,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    feed: DiscoveryFeed | Unset = UNSET,
    kind: list[str] | None | Unset = UNSET,
    page: int | Unset = 1,
) -> Response[DiscoverRequestableResponse | HTTPValidationError | Problem | Problem]:
    """Discover Requestable

     Browse one page of a discovery feed across one, several, or ``all`` kinds.

    Args:
        feed (DiscoveryFeed | Unset): Named discovery feeds a metadata provider can browse.
        kind (list[str] | None | Unset):
        page (int | Unset):  Default: 1.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[DiscoverRequestableResponse | HTTPValidationError | Problem | Problem]
    """

    kwargs = _get_kwargs(
        feed=feed,
        kind=kind,
        page=page,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    feed: DiscoveryFeed | Unset = UNSET,
    kind: list[str] | None | Unset = UNSET,
    page: int | Unset = 1,
) -> DiscoverRequestableResponse | HTTPValidationError | Problem | Problem | None:
    """Discover Requestable

     Browse one page of a discovery feed across one, several, or ``all`` kinds.

    Args:
        feed (DiscoveryFeed | Unset): Named discovery feeds a metadata provider can browse.
        kind (list[str] | None | Unset):
        page (int | Unset):  Default: 1.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        DiscoverRequestableResponse | HTTPValidationError | Problem | Problem
    """

    return (
        await asyncio_detailed(
            client=client,
            feed=feed,
            kind=kind,
            page=page,
        )
    ).parsed
