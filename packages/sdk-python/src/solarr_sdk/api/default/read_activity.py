from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.activity_response import ActivityResponse
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    since: None | str | Unset = UNSET,
    limit: int | Unset = 50,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    json_since: None | str | Unset
    if isinstance(since, Unset):
        json_since = UNSET
    else:
        json_since = since
    params["since"] = json_since

    params["limit"] = limit

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/activity",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> ActivityResponse | HTTPValidationError | Problem | Problem | None:
    if response.status_code == 200:
        response_200 = ActivityResponse.from_dict(response.json())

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
) -> Response[ActivityResponse | HTTPValidationError | Problem | Problem]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    since: None | str | Unset = UNSET,
    limit: int | Unset = 50,
) -> Response[ActivityResponse | HTTPValidationError | Problem | Problem]:
    """Read Activity

     What the host did since a cursor.

    The change feed's ``activity`` notice says this read moved; the client
    asks it with its cursor, so pushed and polled readers see the same
    events through one path (ADR-0063).

    ``limit`` bounds each source (transitions, searches) separately, so a
    ``since`` answer holds up to twice ``limit`` events; a first read
    answers the latest ``limit`` overall.

    Args:
        since (None | str | Unset):
        limit (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ActivityResponse | HTTPValidationError | Problem | Problem]
    """

    kwargs = _get_kwargs(
        since=since,
        limit=limit,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
    since: None | str | Unset = UNSET,
    limit: int | Unset = 50,
) -> ActivityResponse | HTTPValidationError | Problem | Problem | None:
    """Read Activity

     What the host did since a cursor.

    The change feed's ``activity`` notice says this read moved; the client
    asks it with its cursor, so pushed and polled readers see the same
    events through one path (ADR-0063).

    ``limit`` bounds each source (transitions, searches) separately, so a
    ``since`` answer holds up to twice ``limit`` events; a first read
    answers the latest ``limit`` overall.

    Args:
        since (None | str | Unset):
        limit (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ActivityResponse | HTTPValidationError | Problem | Problem
    """

    return sync_detailed(
        client=client,
        since=since,
        limit=limit,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    since: None | str | Unset = UNSET,
    limit: int | Unset = 50,
) -> Response[ActivityResponse | HTTPValidationError | Problem | Problem]:
    """Read Activity

     What the host did since a cursor.

    The change feed's ``activity`` notice says this read moved; the client
    asks it with its cursor, so pushed and polled readers see the same
    events through one path (ADR-0063).

    ``limit`` bounds each source (transitions, searches) separately, so a
    ``since`` answer holds up to twice ``limit`` events; a first read
    answers the latest ``limit`` overall.

    Args:
        since (None | str | Unset):
        limit (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[ActivityResponse | HTTPValidationError | Problem | Problem]
    """

    kwargs = _get_kwargs(
        since=since,
        limit=limit,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    since: None | str | Unset = UNSET,
    limit: int | Unset = 50,
) -> ActivityResponse | HTTPValidationError | Problem | Problem | None:
    """Read Activity

     What the host did since a cursor.

    The change feed's ``activity`` notice says this read moved; the client
    asks it with its cursor, so pushed and polled readers see the same
    events through one path (ADR-0063).

    ``limit`` bounds each source (transitions, searches) separately, so a
    ``since`` answer holds up to twice ``limit`` events; a first read
    answers the latest ``limit`` overall.

    Args:
        since (None | str | Unset):
        limit (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        ActivityResponse | HTTPValidationError | Problem | Problem
    """

    return (
        await asyncio_detailed(
            client=client,
            since=since,
            limit=limit,
        )
    ).parsed
