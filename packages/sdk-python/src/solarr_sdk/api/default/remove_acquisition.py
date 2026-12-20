from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...models.removed_acquisition_response import RemovedAcquisitionResponse
from ...types import UNSET, Response, Unset


def _get_kwargs(
    acquisition_id: str,
    *,
    delete_data: bool | Unset = False,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    params["delete_data"] = delete_data

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "delete",
        "url": "/api/v1/acquisitions/{acquisition_id}".format(
            acquisition_id=quote(str(acquisition_id), safe=""),
        ),
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | RemovedAcquisitionResponse | None:
    if response.status_code == 200:
        response_200 = RemovedAcquisitionResponse.from_dict(response.json())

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
        response_422 = HTTPValidationError.from_dict(response.json())

        return response_422

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[HTTPValidationError | Problem | RemovedAcquisitionResponse]:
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
    delete_data: bool | Unset = False,
) -> Response[HTTPValidationError | Problem | RemovedAcquisitionResponse]:
    """Remove Acquisition

     Clear one queue entry, cancelling its transfer when it has one.

    With ``delete_data``, an imported or failed entry's transfer is removed
    from its client with its data too, unless a guard refuses (ADR-0071);
    ``deleted_data`` and ``detached`` say which.

    Args:
        acquisition_id (str):
        delete_data (bool | Unset):  Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | RemovedAcquisitionResponse]
    """

    kwargs = _get_kwargs(
        acquisition_id=acquisition_id,
        delete_data=delete_data,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    acquisition_id: str,
    *,
    client: AuthenticatedClient,
    delete_data: bool | Unset = False,
) -> HTTPValidationError | Problem | RemovedAcquisitionResponse | None:
    """Remove Acquisition

     Clear one queue entry, cancelling its transfer when it has one.

    With ``delete_data``, an imported or failed entry's transfer is removed
    from its client with its data too, unless a guard refuses (ADR-0071);
    ``deleted_data`` and ``detached`` say which.

    Args:
        acquisition_id (str):
        delete_data (bool | Unset):  Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | RemovedAcquisitionResponse
    """

    return sync_detailed(
        acquisition_id=acquisition_id,
        client=client,
        delete_data=delete_data,
    ).parsed


async def asyncio_detailed(
    acquisition_id: str,
    *,
    client: AuthenticatedClient,
    delete_data: bool | Unset = False,
) -> Response[HTTPValidationError | Problem | RemovedAcquisitionResponse]:
    """Remove Acquisition

     Clear one queue entry, cancelling its transfer when it has one.

    With ``delete_data``, an imported or failed entry's transfer is removed
    from its client with its data too, unless a guard refuses (ADR-0071);
    ``deleted_data`` and ``detached`` say which.

    Args:
        acquisition_id (str):
        delete_data (bool | Unset):  Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | RemovedAcquisitionResponse]
    """

    kwargs = _get_kwargs(
        acquisition_id=acquisition_id,
        delete_data=delete_data,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    acquisition_id: str,
    *,
    client: AuthenticatedClient,
    delete_data: bool | Unset = False,
) -> HTTPValidationError | Problem | RemovedAcquisitionResponse | None:
    """Remove Acquisition

     Clear one queue entry, cancelling its transfer when it has one.

    With ``delete_data``, an imported or failed entry's transfer is removed
    from its client with its data too, unless a guard refuses (ADR-0071);
    ``deleted_data`` and ``detached`` say which.

    Args:
        acquisition_id (str):
        delete_data (bool | Unset):  Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | RemovedAcquisitionResponse
    """

    return (
        await asyncio_detailed(
            acquisition_id=acquisition_id,
            client=client,
            delete_data=delete_data,
        )
    ).parsed
