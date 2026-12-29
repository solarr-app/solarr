from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.media_kind_body import MediaKindBody
from ...models.media_kind_response import MediaKindResponse
from ...models.problem import Problem
from ...types import UNSET, Response


def _get_kwargs(
    owner: str,
    *,
    body: MediaKindBody,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "put",
        "url": "/api/v1/media-kinds/{owner}".format(
            owner=quote(str(owner), safe=""),
        ),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | MediaKindResponse | Problem | str | None:
    if response.status_code == 200:
        response_200 = MediaKindResponse.from_dict(response.json())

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

    if response.status_code == 413:
        response_413 = response.text
        return response_413

    if response.status_code == 422:
        response_422 = HTTPValidationError.from_dict(response.json())

        return response_422

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[HTTPValidationError | MediaKindResponse | Problem | str]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    owner: str,
    *,
    client: AuthenticatedClient,
    body: MediaKindBody,
) -> Response[HTTPValidationError | MediaKindResponse | Problem | str]:
    """Update Media Kind

     Switch an optional media kind on or off.

    Off lists, searches and refreshes nothing of the kind and deletes
    nothing; a download already sent is still imported.

    Args:
        owner (str):
        body (MediaKindBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | MediaKindResponse | Problem | str]
    """

    kwargs = _get_kwargs(
        owner=owner,
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    owner: str,
    *,
    client: AuthenticatedClient,
    body: MediaKindBody,
) -> HTTPValidationError | MediaKindResponse | Problem | str | None:
    """Update Media Kind

     Switch an optional media kind on or off.

    Off lists, searches and refreshes nothing of the kind and deletes
    nothing; a download already sent is still imported.

    Args:
        owner (str):
        body (MediaKindBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | MediaKindResponse | Problem | str
    """

    return sync_detailed(
        owner=owner,
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    owner: str,
    *,
    client: AuthenticatedClient,
    body: MediaKindBody,
) -> Response[HTTPValidationError | MediaKindResponse | Problem | str]:
    """Update Media Kind

     Switch an optional media kind on or off.

    Off lists, searches and refreshes nothing of the kind and deletes
    nothing; a download already sent is still imported.

    Args:
        owner (str):
        body (MediaKindBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | MediaKindResponse | Problem | str]
    """

    kwargs = _get_kwargs(
        owner=owner,
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    owner: str,
    *,
    client: AuthenticatedClient,
    body: MediaKindBody,
) -> HTTPValidationError | MediaKindResponse | Problem | str | None:
    """Update Media Kind

     Switch an optional media kind on or off.

    Off lists, searches and refreshes nothing of the kind and deletes
    nothing; a download already sent is still imported.

    Args:
        owner (str):
        body (MediaKindBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | MediaKindResponse | Problem | str
    """

    return (
        await asyncio_detailed(
            owner=owner,
            client=client,
            body=body,
        )
    ).parsed
