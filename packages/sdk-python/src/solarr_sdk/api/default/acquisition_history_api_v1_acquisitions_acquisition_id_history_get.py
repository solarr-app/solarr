from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.acquisition_transition_response import AcquisitionTransitionResponse
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...types import UNSET, Response


def _get_kwargs(
    acquisition_id: str,
) -> dict[str, Any]:

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/acquisitions/{acquisition_id}/history".format(
            acquisition_id=quote(str(acquisition_id), safe=""),
        ),
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | list[AcquisitionTransitionResponse] | None:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in _response_200:
            response_200_item = AcquisitionTransitionResponse.from_dict(
                response_200_item_data
            )

            response_200.append(response_200_item)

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
) -> Response[HTTPValidationError | Problem | list[AcquisitionTransitionResponse]]:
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
) -> Response[HTTPValidationError | Problem | list[AcquisitionTransitionResponse]]:
    """Acquisition History

    Args:
        acquisition_id (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | list[AcquisitionTransitionResponse]]
    """

    kwargs = _get_kwargs(
        acquisition_id=acquisition_id,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    acquisition_id: str,
    *,
    client: AuthenticatedClient,
) -> HTTPValidationError | Problem | list[AcquisitionTransitionResponse] | None:
    """Acquisition History

    Args:
        acquisition_id (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | list[AcquisitionTransitionResponse]
    """

    return sync_detailed(
        acquisition_id=acquisition_id,
        client=client,
    ).parsed


async def asyncio_detailed(
    acquisition_id: str,
    *,
    client: AuthenticatedClient,
) -> Response[HTTPValidationError | Problem | list[AcquisitionTransitionResponse]]:
    """Acquisition History

    Args:
        acquisition_id (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | list[AcquisitionTransitionResponse]]
    """

    kwargs = _get_kwargs(
        acquisition_id=acquisition_id,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    acquisition_id: str,
    *,
    client: AuthenticatedClient,
) -> HTTPValidationError | Problem | list[AcquisitionTransitionResponse] | None:
    """Acquisition History

    Args:
        acquisition_id (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | list[AcquisitionTransitionResponse]
    """

    return (
        await asyncio_detailed(
            acquisition_id=acquisition_id,
            client=client,
        )
    ).parsed
