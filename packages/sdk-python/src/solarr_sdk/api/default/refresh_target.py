from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...models.refresh_response import RefreshResponse
from ...types import UNSET, Response


def _get_kwargs(
    owner: str,
    key: str,
) -> dict[str, Any]:

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/api/v1/library/{owner}/{key}/refresh".format(
            owner=quote(str(owner), safe=""),
            key=quote(str(key), safe=""),
        ),
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | Problem | RefreshResponse | None:
    if response.status_code == 200:
        response_200 = RefreshResponse.from_dict(response.json())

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

    if response.status_code == 502:
        response_502 = Problem.from_dict(response.json())

        return response_502

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[HTTPValidationError | Problem | Problem | RefreshResponse]:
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
) -> Response[HTTPValidationError | Problem | Problem | RefreshResponse]:
    """Refresh Target

     Read one target's catalog and metadata again from its provider (ADR-0056).

    Runs in the request: one title is one provider lookup. New items take
    the monitoring upstream gives them; items the provider no longer lists
    are kept.

    Args:
        owner (str):
        key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | RefreshResponse]
    """

    kwargs = _get_kwargs(
        owner=owner,
        key=key,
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
) -> HTTPValidationError | Problem | Problem | RefreshResponse | None:
    """Refresh Target

     Read one target's catalog and metadata again from its provider (ADR-0056).

    Runs in the request: one title is one provider lookup. New items take
    the monitoring upstream gives them; items the provider no longer lists
    are kept.

    Args:
        owner (str):
        key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | RefreshResponse
    """

    return sync_detailed(
        owner=owner,
        key=key,
        client=client,
    ).parsed


async def asyncio_detailed(
    owner: str,
    key: str,
    *,
    client: AuthenticatedClient,
) -> Response[HTTPValidationError | Problem | Problem | RefreshResponse]:
    """Refresh Target

     Read one target's catalog and metadata again from its provider (ADR-0056).

    Runs in the request: one title is one provider lookup. New items take
    the monitoring upstream gives them; items the provider no longer lists
    are kept.

    Args:
        owner (str):
        key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | RefreshResponse]
    """

    kwargs = _get_kwargs(
        owner=owner,
        key=key,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    owner: str,
    key: str,
    *,
    client: AuthenticatedClient,
) -> HTTPValidationError | Problem | Problem | RefreshResponse | None:
    """Refresh Target

     Read one target's catalog and metadata again from its provider (ADR-0056).

    Runs in the request: one title is one provider lookup. New items take
    the monitoring upstream gives them; items the provider no longer lists
    are kept.

    Args:
        owner (str):
        key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | RefreshResponse
    """

    return (
        await asyncio_detailed(
            owner=owner,
            key=key,
            client=client,
        )
    ).parsed
