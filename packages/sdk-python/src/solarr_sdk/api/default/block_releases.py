from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.block_releases_body import BlockReleasesBody
from ...models.block_releases_response import BlockReleasesResponse
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...types import UNSET, Response


def _get_kwargs(
    *,
    body: BlockReleasesBody,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/api/v1/blocklist",
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> BlockReleasesResponse | HTTPValidationError | Problem | Problem | str | None:
    if response.status_code == 200:
        response_200 = BlockReleasesResponse.from_dict(response.json())

        return response_200

    if response.status_code == 401:
        response_401 = Problem.from_dict(response.json())

        return response_401

    if response.status_code == 403:
        response_403 = Problem.from_dict(response.json())

        return response_403

    if response.status_code == 413:
        response_413 = response.text
        return response_413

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
) -> Response[BlockReleasesResponse | HTTPValidationError | Problem | Problem | str]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    body: BlockReleasesBody,
) -> Response[BlockReleasesResponse | HTTPValidationError | Problem | Problem | str]:
    """Block Releases

     Block each selected acquisition's release, then remove or search as asked.

    Not retried by clients: a repeat of a request whose answer was lost
    would remove or search a second time. Blocking itself is idempotent.

    Args:
        body (BlockReleasesBody): Block the releases of the selected acquisitions (ADR-0046
            Decision 6).

            Every follow-up is its own opt-in: ``remove`` clears each queue entry and
            cancels its transfer, ``delete_data`` (only with ``remove``) also deletes
            the downloaded data, and ``search`` starts a search operation for exactly
            that acquisition's target and items. Omitted, a block changes nothing but
            the blocklist.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[BlockReleasesResponse | HTTPValidationError | Problem | Problem | str]
    """

    kwargs = _get_kwargs(
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
    body: BlockReleasesBody,
) -> BlockReleasesResponse | HTTPValidationError | Problem | Problem | str | None:
    """Block Releases

     Block each selected acquisition's release, then remove or search as asked.

    Not retried by clients: a repeat of a request whose answer was lost
    would remove or search a second time. Blocking itself is idempotent.

    Args:
        body (BlockReleasesBody): Block the releases of the selected acquisitions (ADR-0046
            Decision 6).

            Every follow-up is its own opt-in: ``remove`` clears each queue entry and
            cancels its transfer, ``delete_data`` (only with ``remove``) also deletes
            the downloaded data, and ``search`` starts a search operation for exactly
            that acquisition's target and items. Omitted, a block changes nothing but
            the blocklist.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        BlockReleasesResponse | HTTPValidationError | Problem | Problem | str
    """

    return sync_detailed(
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    body: BlockReleasesBody,
) -> Response[BlockReleasesResponse | HTTPValidationError | Problem | Problem | str]:
    """Block Releases

     Block each selected acquisition's release, then remove or search as asked.

    Not retried by clients: a repeat of a request whose answer was lost
    would remove or search a second time. Blocking itself is idempotent.

    Args:
        body (BlockReleasesBody): Block the releases of the selected acquisitions (ADR-0046
            Decision 6).

            Every follow-up is its own opt-in: ``remove`` clears each queue entry and
            cancels its transfer, ``delete_data`` (only with ``remove``) also deletes
            the downloaded data, and ``search`` starts a search operation for exactly
            that acquisition's target and items. Omitted, a block changes nothing but
            the blocklist.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[BlockReleasesResponse | HTTPValidationError | Problem | Problem | str]
    """

    kwargs = _get_kwargs(
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    body: BlockReleasesBody,
) -> BlockReleasesResponse | HTTPValidationError | Problem | Problem | str | None:
    """Block Releases

     Block each selected acquisition's release, then remove or search as asked.

    Not retried by clients: a repeat of a request whose answer was lost
    would remove or search a second time. Blocking itself is idempotent.

    Args:
        body (BlockReleasesBody): Block the releases of the selected acquisitions (ADR-0046
            Decision 6).

            Every follow-up is its own opt-in: ``remove`` clears each queue entry and
            cancels its transfer, ``delete_data`` (only with ``remove``) also deletes
            the downloaded data, and ``search`` starts a search operation for exactly
            that acquisition's target and items. Omitted, a block changes nothing but
            the blocklist.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        BlockReleasesResponse | HTTPValidationError | Problem | Problem | str
    """

    return (
        await asyncio_detailed(
            client=client,
            body=body,
        )
    ).parsed
