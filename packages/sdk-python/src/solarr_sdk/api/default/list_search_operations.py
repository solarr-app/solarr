from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...models.search_operation_response import SearchOperationResponse
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    target: list[str] | None | Unset = UNSET,
    limit: int | Unset = 20,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    json_target: list[str] | None | Unset
    if isinstance(target, Unset):
        json_target = UNSET
    elif isinstance(target, list):
        json_target = target

    else:
        json_target = target
    params["target"] = json_target

    params["limit"] = limit

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/search-operations",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | Problem | list[SearchOperationResponse] | None:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in _response_200:
            response_200_item = SearchOperationResponse.from_dict(
                response_200_item_data
            )

            response_200.append(response_200_item)

        return response_200

    if response.status_code == 401:
        response_401 = Problem.from_dict(response.json())

        return response_401

    if response.status_code == 403:
        response_403 = Problem.from_dict(response.json())

        return response_403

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

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[HTTPValidationError | Problem | Problem | list[SearchOperationResponse]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    target: list[str] | None | Unset = UNSET,
    limit: int | Unset = 20,
) -> Response[HTTPValidationError | Problem | Problem | list[SearchOperationResponse]]:
    """List Search Operations

     Searches for the given titles: every active one and the newest ``limit`` finished.

    Without ``target``, every search still in progress across the library,
    oldest first: what the top bar's activity shows as running.

    Args:
        target (list[str] | None | Unset):
        limit (int | Unset):  Default: 20.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | list[SearchOperationResponse]]
    """

    kwargs = _get_kwargs(
        target=target,
        limit=limit,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
    target: list[str] | None | Unset = UNSET,
    limit: int | Unset = 20,
) -> HTTPValidationError | Problem | Problem | list[SearchOperationResponse] | None:
    """List Search Operations

     Searches for the given titles: every active one and the newest ``limit`` finished.

    Without ``target``, every search still in progress across the library,
    oldest first: what the top bar's activity shows as running.

    Args:
        target (list[str] | None | Unset):
        limit (int | Unset):  Default: 20.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | list[SearchOperationResponse]
    """

    return sync_detailed(
        client=client,
        target=target,
        limit=limit,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    target: list[str] | None | Unset = UNSET,
    limit: int | Unset = 20,
) -> Response[HTTPValidationError | Problem | Problem | list[SearchOperationResponse]]:
    """List Search Operations

     Searches for the given titles: every active one and the newest ``limit`` finished.

    Without ``target``, every search still in progress across the library,
    oldest first: what the top bar's activity shows as running.

    Args:
        target (list[str] | None | Unset):
        limit (int | Unset):  Default: 20.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | list[SearchOperationResponse]]
    """

    kwargs = _get_kwargs(
        target=target,
        limit=limit,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    target: list[str] | None | Unset = UNSET,
    limit: int | Unset = 20,
) -> HTTPValidationError | Problem | Problem | list[SearchOperationResponse] | None:
    """List Search Operations

     Searches for the given titles: every active one and the newest ``limit`` finished.

    Without ``target``, every search still in progress across the library,
    oldest first: what the top bar's activity shows as running.

    Args:
        target (list[str] | None | Unset):
        limit (int | Unset):  Default: 20.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | list[SearchOperationResponse]
    """

    return (
        await asyncio_detailed(
            client=client,
            target=target,
            limit=limit,
        )
    ).parsed
