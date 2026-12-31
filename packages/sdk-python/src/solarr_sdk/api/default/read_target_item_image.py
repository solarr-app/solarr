from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...types import UNSET, Response


def _get_kwargs(
    owner: str,
    key: str,
    item: str,
) -> dict[str, Any]:

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/library/{owner}/{key}/items/{item}/image".format(
            owner=quote(str(owner), safe=""),
            key=quote(str(key), safe=""),
            item=quote(str(item), safe=""),
        ),
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | None:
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

    if response.status_code == 502:
        response_502 = Problem.from_dict(response.json())

        return response_502

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[HTTPValidationError | Problem]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    owner: str,
    key: str,
    item: str,
    *,
    client: AuthenticatedClient,
) -> Response[HTTPValidationError | Problem]:
    """Read Target Item Image

     The still of one item, fetched once from its provider and then served from disk.

    Args:
        owner (str):
        key (str):
        item (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem]
    """

    kwargs = _get_kwargs(
        owner=owner,
        key=key,
        item=item,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    owner: str,
    key: str,
    item: str,
    *,
    client: AuthenticatedClient,
) -> HTTPValidationError | Problem | None:
    """Read Target Item Image

     The still of one item, fetched once from its provider and then served from disk.

    Args:
        owner (str):
        key (str):
        item (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem
    """

    return sync_detailed(
        owner=owner,
        key=key,
        item=item,
        client=client,
    ).parsed


async def asyncio_detailed(
    owner: str,
    key: str,
    item: str,
    *,
    client: AuthenticatedClient,
) -> Response[HTTPValidationError | Problem]:
    """Read Target Item Image

     The still of one item, fetched once from its provider and then served from disk.

    Args:
        owner (str):
        key (str):
        item (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem]
    """

    kwargs = _get_kwargs(
        owner=owner,
        key=key,
        item=item,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    owner: str,
    key: str,
    item: str,
    *,
    client: AuthenticatedClient,
) -> HTTPValidationError | Problem | None:
    """Read Target Item Image

     The still of one item, fetched once from its provider and then served from disk.

    Args:
        owner (str):
        key (str):
        item (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem
    """

    return (
        await asyncio_detailed(
            owner=owner,
            key=key,
            item=item,
            client=client,
        )
    ).parsed
