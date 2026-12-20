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
    acquisition_id: str,
    *,
    category: str | Unset = "",
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    params["category"] = category

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/api/v1/acquisitions/{acquisition_id}/retry".format(
            acquisition_id=quote(str(acquisition_id), safe=""),
        ),
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | Problem | QueueRowResponse | None:
    if response.status_code == 201:
        response_201 = QueueRowResponse.from_dict(response.json())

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
) -> Response[HTTPValidationError | Problem | Problem | QueueRowResponse]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    acquisition_id: str,
    *,
    client: AuthenticatedClient,
    category: str | Unset = "",
) -> Response[HTTPValidationError | Problem | Problem | QueueRowResponse]:
    """Retry Acquisition

     Search and grab again for the same target and items, as a new entry.

    Args:
        acquisition_id (str):
        category (str | Unset):  Default: ''.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | QueueRowResponse]
    """

    kwargs = _get_kwargs(
        acquisition_id=acquisition_id,
        category=category,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    acquisition_id: str,
    *,
    client: AuthenticatedClient,
    category: str | Unset = "",
) -> HTTPValidationError | Problem | Problem | QueueRowResponse | None:
    """Retry Acquisition

     Search and grab again for the same target and items, as a new entry.

    Args:
        acquisition_id (str):
        category (str | Unset):  Default: ''.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | QueueRowResponse
    """

    return sync_detailed(
        acquisition_id=acquisition_id,
        client=client,
        category=category,
    ).parsed


async def asyncio_detailed(
    acquisition_id: str,
    *,
    client: AuthenticatedClient,
    category: str | Unset = "",
) -> Response[HTTPValidationError | Problem | Problem | QueueRowResponse]:
    """Retry Acquisition

     Search and grab again for the same target and items, as a new entry.

    Args:
        acquisition_id (str):
        category (str | Unset):  Default: ''.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | QueueRowResponse]
    """

    kwargs = _get_kwargs(
        acquisition_id=acquisition_id,
        category=category,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    acquisition_id: str,
    *,
    client: AuthenticatedClient,
    category: str | Unset = "",
) -> HTTPValidationError | Problem | Problem | QueueRowResponse | None:
    """Retry Acquisition

     Search and grab again for the same target and items, as a new entry.

    Args:
        acquisition_id (str):
        category (str | Unset):  Default: ''.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | QueueRowResponse
    """

    return (
        await asyncio_detailed(
            acquisition_id=acquisition_id,
            client=client,
            category=category,
        )
    ).parsed
