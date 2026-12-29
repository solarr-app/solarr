from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...models.queue_row_response import QueueRowResponse
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    target: None | str | Unset = UNSET,
    category: str | Unset = "",
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    json_target: None | str | Unset
    if isinstance(target, Unset):
        json_target = UNSET
    else:
        json_target = target
    params["target"] = json_target

    params["category"] = category

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/api/v1/upgrades",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | Problem | list[QueueRowResponse] | None:
    if response.status_code == 201:
        response_201 = []
        _response_201 = response.json()
        for response_201_item_data in _response_201:
            response_201_item = QueueRowResponse.from_dict(response_201_item_data)

            response_201.append(response_201_item)

        return response_201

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

    if response.status_code == 504:
        response_504 = Problem.from_dict(response.json())

        return response_504

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[HTTPValidationError | Problem | Problem | list[QueueRowResponse]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    target: None | str | Unset = UNSET,
    category: str | Unset = "",
) -> Response[HTTPValidationError | Problem | Problem | list[QueueRowResponse]]:
    """Run Upgrades

     Start an acquisition for each monitored item that is missing, below its
    cutoff, or has had files missing for a day.

    Args:
        target (None | str | Unset):
        category (str | Unset):  Default: ''.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | list[QueueRowResponse]]
    """

    kwargs = _get_kwargs(
        target=target,
        category=category,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
    target: None | str | Unset = UNSET,
    category: str | Unset = "",
) -> HTTPValidationError | Problem | Problem | list[QueueRowResponse] | None:
    """Run Upgrades

     Start an acquisition for each monitored item that is missing, below its
    cutoff, or has had files missing for a day.

    Args:
        target (None | str | Unset):
        category (str | Unset):  Default: ''.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | list[QueueRowResponse]
    """

    return sync_detailed(
        client=client,
        target=target,
        category=category,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    target: None | str | Unset = UNSET,
    category: str | Unset = "",
) -> Response[HTTPValidationError | Problem | Problem | list[QueueRowResponse]]:
    """Run Upgrades

     Start an acquisition for each monitored item that is missing, below its
    cutoff, or has had files missing for a day.

    Args:
        target (None | str | Unset):
        category (str | Unset):  Default: ''.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | list[QueueRowResponse]]
    """

    kwargs = _get_kwargs(
        target=target,
        category=category,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    target: None | str | Unset = UNSET,
    category: str | Unset = "",
) -> HTTPValidationError | Problem | Problem | list[QueueRowResponse] | None:
    """Run Upgrades

     Start an acquisition for each monitored item that is missing, below its
    cutoff, or has had files missing for a day.

    Args:
        target (None | str | Unset):
        category (str | Unset):  Default: ''.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | list[QueueRowResponse]
    """

    return (
        await asyncio_detailed(
            client=client,
            target=target,
            category=category,
        )
    ).parsed
