from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.library_removal_response import LibraryRemovalResponse
from ...models.problem import Problem
from ...types import UNSET, Response


def _get_kwargs(
    removal_id: str,
) -> dict[str, Any]:

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/library-removals/{removal_id}".format(
            removal_id=quote(str(removal_id), safe=""),
        ),
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | LibraryRemovalResponse | Problem | None:
    if response.status_code == 200:
        response_200 = LibraryRemovalResponse.from_dict(response.json())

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

    if response.status_code == 422:
        response_422 = HTTPValidationError.from_dict(response.json())

        return response_422

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[HTTPValidationError | LibraryRemovalResponse | Problem]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    removal_id: str,
    *,
    client: AuthenticatedClient,
) -> Response[HTTPValidationError | LibraryRemovalResponse | Problem]:
    """Get Library Removal

    Args:
        removal_id (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | LibraryRemovalResponse | Problem]
    """

    kwargs = _get_kwargs(
        removal_id=removal_id,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    removal_id: str,
    *,
    client: AuthenticatedClient,
) -> HTTPValidationError | LibraryRemovalResponse | Problem | None:
    """Get Library Removal

    Args:
        removal_id (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | LibraryRemovalResponse | Problem
    """

    return sync_detailed(
        removal_id=removal_id,
        client=client,
    ).parsed


async def asyncio_detailed(
    removal_id: str,
    *,
    client: AuthenticatedClient,
) -> Response[HTTPValidationError | LibraryRemovalResponse | Problem]:
    """Get Library Removal

    Args:
        removal_id (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | LibraryRemovalResponse | Problem]
    """

    kwargs = _get_kwargs(
        removal_id=removal_id,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    removal_id: str,
    *,
    client: AuthenticatedClient,
) -> HTTPValidationError | LibraryRemovalResponse | Problem | None:
    """Get Library Removal

    Args:
        removal_id (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | LibraryRemovalResponse | Problem
    """

    return (
        await asyncio_detailed(
            removal_id=removal_id,
            client=client,
        )
    ).parsed
