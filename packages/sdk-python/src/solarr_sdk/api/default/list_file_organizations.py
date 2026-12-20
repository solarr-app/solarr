from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.file_organization_operations_response import (
    FileOrganizationOperationsResponse,
)
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    owner: str,
    key: str,
    limit: int | Unset = 10,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    params["owner"] = owner

    params["key"] = key

    params["limit"] = limit

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/file-organization",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> FileOrganizationOperationsResponse | HTTPValidationError | Problem | None:
    if response.status_code == 200:
        response_200 = FileOrganizationOperationsResponse.from_dict(response.json())

        return response_200

    if response.status_code == 401:
        response_401 = Problem.from_dict(response.json())

        return response_401

    if response.status_code == 403:
        response_403 = Problem.from_dict(response.json())

        return response_403

    if response.status_code == 422:
        response_422 = HTTPValidationError.from_dict(response.json())

        return response_422

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[FileOrganizationOperationsResponse | HTTPValidationError | Problem]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    owner: str,
    key: str,
    limit: int | Unset = 10,
) -> Response[FileOrganizationOperationsResponse | HTTPValidationError | Problem]:
    """List File Organizations

    Args:
        owner (str):
        key (str):
        limit (int | Unset):  Default: 10.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[FileOrganizationOperationsResponse | HTTPValidationError | Problem]
    """

    kwargs = _get_kwargs(
        owner=owner,
        key=key,
        limit=limit,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
    owner: str,
    key: str,
    limit: int | Unset = 10,
) -> FileOrganizationOperationsResponse | HTTPValidationError | Problem | None:
    """List File Organizations

    Args:
        owner (str):
        key (str):
        limit (int | Unset):  Default: 10.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        FileOrganizationOperationsResponse | HTTPValidationError | Problem
    """

    return sync_detailed(
        client=client,
        owner=owner,
        key=key,
        limit=limit,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    owner: str,
    key: str,
    limit: int | Unset = 10,
) -> Response[FileOrganizationOperationsResponse | HTTPValidationError | Problem]:
    """List File Organizations

    Args:
        owner (str):
        key (str):
        limit (int | Unset):  Default: 10.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[FileOrganizationOperationsResponse | HTTPValidationError | Problem]
    """

    kwargs = _get_kwargs(
        owner=owner,
        key=key,
        limit=limit,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    owner: str,
    key: str,
    limit: int | Unset = 10,
) -> FileOrganizationOperationsResponse | HTTPValidationError | Problem | None:
    """List File Organizations

    Args:
        owner (str):
        key (str):
        limit (int | Unset):  Default: 10.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        FileOrganizationOperationsResponse | HTTPValidationError | Problem
    """

    return (
        await asyncio_detailed(
            client=client,
            owner=owner,
            key=key,
            limit=limit,
        )
    ).parsed
