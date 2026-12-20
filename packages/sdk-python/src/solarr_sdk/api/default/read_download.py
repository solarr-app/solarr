from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.download_status_response import DownloadStatusResponse
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...types import UNSET, Response, Unset


def _get_kwargs(
    acquisition_id: str,
    *,
    details: bool | Unset = False,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    params["details"] = details

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/acquisitions/{acquisition_id}/download".format(
            acquisition_id=quote(str(acquisition_id), safe=""),
        ),
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> DownloadStatusResponse | HTTPValidationError | Problem | None:
    if response.status_code == 200:
        response_200 = DownloadStatusResponse.from_dict(response.json())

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
) -> Response[DownloadStatusResponse | HTTPValidationError | Problem]:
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
    details: bool | Unset = False,
) -> Response[DownloadStatusResponse | HTTPValidationError | Problem]:
    """Read Download

     Read one acquisition's live transfer without changing queue state.

    Args:
        acquisition_id (str):
        details (bool | Unset):  Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[DownloadStatusResponse | HTTPValidationError | Problem]
    """

    kwargs = _get_kwargs(
        acquisition_id=acquisition_id,
        details=details,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    acquisition_id: str,
    *,
    client: AuthenticatedClient,
    details: bool | Unset = False,
) -> DownloadStatusResponse | HTTPValidationError | Problem | None:
    """Read Download

     Read one acquisition's live transfer without changing queue state.

    Args:
        acquisition_id (str):
        details (bool | Unset):  Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        DownloadStatusResponse | HTTPValidationError | Problem
    """

    return sync_detailed(
        acquisition_id=acquisition_id,
        client=client,
        details=details,
    ).parsed


async def asyncio_detailed(
    acquisition_id: str,
    *,
    client: AuthenticatedClient,
    details: bool | Unset = False,
) -> Response[DownloadStatusResponse | HTTPValidationError | Problem]:
    """Read Download

     Read one acquisition's live transfer without changing queue state.

    Args:
        acquisition_id (str):
        details (bool | Unset):  Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[DownloadStatusResponse | HTTPValidationError | Problem]
    """

    kwargs = _get_kwargs(
        acquisition_id=acquisition_id,
        details=details,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    acquisition_id: str,
    *,
    client: AuthenticatedClient,
    details: bool | Unset = False,
) -> DownloadStatusResponse | HTTPValidationError | Problem | None:
    """Read Download

     Read one acquisition's live transfer without changing queue state.

    Args:
        acquisition_id (str):
        details (bool | Unset):  Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        DownloadStatusResponse | HTTPValidationError | Problem
    """

    return (
        await asyncio_detailed(
            acquisition_id=acquisition_id,
            client=client,
            details=details,
        )
    ).parsed
