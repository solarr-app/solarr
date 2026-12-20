from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.cleanup_candidate_page_response import CleanupCandidatePageResponse
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    scan_id: str,
    preset: str | Unset = "all",
    status: str | Unset = "candidate",
    sort: str | Unset = "title",
    direction: str | Unset = "asc",
    offset: int | Unset = 0,
    limit: int | Unset = 50,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    params["scan_id"] = scan_id

    params["preset"] = preset

    params["status"] = status

    params["sort"] = sort

    params["direction"] = direction

    params["offset"] = offset

    params["limit"] = limit

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/cleanup/candidates",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> CleanupCandidatePageResponse | HTTPValidationError | Problem | Problem | None:
    if response.status_code == 200:
        response_200 = CleanupCandidatePageResponse.from_dict(response.json())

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
) -> Response[CleanupCandidatePageResponse | HTTPValidationError | Problem | Problem]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    scan_id: str,
    preset: str | Unset = "all",
    status: str | Unset = "candidate",
    sort: str | Unset = "title",
    direction: str | Unset = "asc",
    offset: int | Unset = 0,
    limit: int | Unset = 50,
) -> Response[CleanupCandidatePageResponse | HTTPValidationError | Problem | Problem]:
    """List Cleanup Candidates

    Args:
        scan_id (str):
        preset (str | Unset):  Default: 'all'.
        status (str | Unset):  Default: 'candidate'.
        sort (str | Unset):  Default: 'title'.
        direction (str | Unset):  Default: 'asc'.
        offset (int | Unset):  Default: 0.
        limit (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[CleanupCandidatePageResponse | HTTPValidationError | Problem | Problem]
    """

    kwargs = _get_kwargs(
        scan_id=scan_id,
        preset=preset,
        status=status,
        sort=sort,
        direction=direction,
        offset=offset,
        limit=limit,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
    scan_id: str,
    preset: str | Unset = "all",
    status: str | Unset = "candidate",
    sort: str | Unset = "title",
    direction: str | Unset = "asc",
    offset: int | Unset = 0,
    limit: int | Unset = 50,
) -> CleanupCandidatePageResponse | HTTPValidationError | Problem | Problem | None:
    """List Cleanup Candidates

    Args:
        scan_id (str):
        preset (str | Unset):  Default: 'all'.
        status (str | Unset):  Default: 'candidate'.
        sort (str | Unset):  Default: 'title'.
        direction (str | Unset):  Default: 'asc'.
        offset (int | Unset):  Default: 0.
        limit (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        CleanupCandidatePageResponse | HTTPValidationError | Problem | Problem
    """

    return sync_detailed(
        client=client,
        scan_id=scan_id,
        preset=preset,
        status=status,
        sort=sort,
        direction=direction,
        offset=offset,
        limit=limit,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    scan_id: str,
    preset: str | Unset = "all",
    status: str | Unset = "candidate",
    sort: str | Unset = "title",
    direction: str | Unset = "asc",
    offset: int | Unset = 0,
    limit: int | Unset = 50,
) -> Response[CleanupCandidatePageResponse | HTTPValidationError | Problem | Problem]:
    """List Cleanup Candidates

    Args:
        scan_id (str):
        preset (str | Unset):  Default: 'all'.
        status (str | Unset):  Default: 'candidate'.
        sort (str | Unset):  Default: 'title'.
        direction (str | Unset):  Default: 'asc'.
        offset (int | Unset):  Default: 0.
        limit (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[CleanupCandidatePageResponse | HTTPValidationError | Problem | Problem]
    """

    kwargs = _get_kwargs(
        scan_id=scan_id,
        preset=preset,
        status=status,
        sort=sort,
        direction=direction,
        offset=offset,
        limit=limit,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    scan_id: str,
    preset: str | Unset = "all",
    status: str | Unset = "candidate",
    sort: str | Unset = "title",
    direction: str | Unset = "asc",
    offset: int | Unset = 0,
    limit: int | Unset = 50,
) -> CleanupCandidatePageResponse | HTTPValidationError | Problem | Problem | None:
    """List Cleanup Candidates

    Args:
        scan_id (str):
        preset (str | Unset):  Default: 'all'.
        status (str | Unset):  Default: 'candidate'.
        sort (str | Unset):  Default: 'title'.
        direction (str | Unset):  Default: 'asc'.
        offset (int | Unset):  Default: 0.
        limit (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        CleanupCandidatePageResponse | HTTPValidationError | Problem | Problem
    """

    return (
        await asyncio_detailed(
            client=client,
            scan_id=scan_id,
            preset=preset,
            status=status,
            sort=sort,
            direction=direction,
            offset=offset,
            limit=limit,
        )
    ).parsed
