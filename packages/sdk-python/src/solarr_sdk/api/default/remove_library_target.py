from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...models.removed_target_response import RemovedTargetResponse
from ...types import UNSET, Response, Unset


def _get_kwargs(
    owner: str,
    key: str,
    *,
    delete_files: bool | Unset = False,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    params["delete_files"] = delete_files

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "delete",
        "url": "/api/v1/library/{owner}/{key}".format(
            owner=quote(str(owner), safe=""),
            key=quote(str(key), safe=""),
        ),
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | RemovedTargetResponse | None:
    if response.status_code == 200:
        response_200 = RemovedTargetResponse.from_dict(response.json())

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
) -> Response[HTTPValidationError | Problem | RemovedTargetResponse]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    owner: str,
    key: str,
    *,
    client: AuthenticatedClient,
    delete_files: bool | Unset = False,
) -> Response[HTTPValidationError | Problem | RemovedTargetResponse]:
    """Remove Library Target

     Remove any kind's target, and every host-owned fact keyed on it.

    Args:
        owner (str):
        key (str):
        delete_files (bool | Unset):  Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | RemovedTargetResponse]
    """

    kwargs = _get_kwargs(
        owner=owner,
        key=key,
        delete_files=delete_files,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    owner: str,
    key: str,
    *,
    client: AuthenticatedClient,
    delete_files: bool | Unset = False,
) -> HTTPValidationError | Problem | RemovedTargetResponse | None:
    """Remove Library Target

     Remove any kind's target, and every host-owned fact keyed on it.

    Args:
        owner (str):
        key (str):
        delete_files (bool | Unset):  Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | RemovedTargetResponse
    """

    return sync_detailed(
        owner=owner,
        key=key,
        client=client,
        delete_files=delete_files,
    ).parsed


async def asyncio_detailed(
    owner: str,
    key: str,
    *,
    client: AuthenticatedClient,
    delete_files: bool | Unset = False,
) -> Response[HTTPValidationError | Problem | RemovedTargetResponse]:
    """Remove Library Target

     Remove any kind's target, and every host-owned fact keyed on it.

    Args:
        owner (str):
        key (str):
        delete_files (bool | Unset):  Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | RemovedTargetResponse]
    """

    kwargs = _get_kwargs(
        owner=owner,
        key=key,
        delete_files=delete_files,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    owner: str,
    key: str,
    *,
    client: AuthenticatedClient,
    delete_files: bool | Unset = False,
) -> HTTPValidationError | Problem | RemovedTargetResponse | None:
    """Remove Library Target

     Remove any kind's target, and every host-owned fact keyed on it.

    Args:
        owner (str):
        key (str):
        delete_files (bool | Unset):  Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | RemovedTargetResponse
    """

    return (
        await asyncio_detailed(
            owner=owner,
            key=key,
            client=client,
            delete_files=delete_files,
        )
    ).parsed
