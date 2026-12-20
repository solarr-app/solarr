from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.page_envelope_wanted_title_response import (
    PageEnvelopeWantedTitleResponse,
)
from ...models.problem import Problem
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    kind: None | str | Unset = UNSET,
    missing_only: bool | Unset = False,
    cutoff_unmet: bool | Unset = False,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    json_kind: None | str | Unset
    if isinstance(kind, Unset):
        json_kind = UNSET
    else:
        json_kind = kind
    params["kind"] = json_kind

    params["missing_only"] = missing_only

    params["cutoff_unmet"] = cutoff_unmet

    params["page"] = page

    params["page_size"] = page_size

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/wanted-titles",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | PageEnvelopeWantedTitleResponse | Problem | None:
    if response.status_code == 200:
        response_200 = PageEnvelopeWantedTitleResponse.from_dict(response.json())

        return response_200

    if response.status_code == 401:
        response_401 = Problem.from_dict(response.json())

        return response_401

    if response.status_code == 403:
        response_403 = Problem.from_dict(response.json())

        return response_403

    if response.status_code == 422:
        response_422 = HTTPValidationError.from_dict(response.json())

        return response_422

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[HTTPValidationError | PageEnvelopeWantedTitleResponse | Problem]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    kind: None | str | Unset = UNSET,
    missing_only: bool | Unset = False,
    cutoff_unmet: bool | Unset = False,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> Response[HTTPValidationError | PageEnvelopeWantedTitleResponse | Problem]:
    """Read Wanted Titles

     The wanted items counted per title, in the same order.

    Args:
        kind (None | str | Unset):
        missing_only (bool | Unset):  Default: False.
        cutoff_unmet (bool | Unset):  Default: False.
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | PageEnvelopeWantedTitleResponse | Problem]
    """

    kwargs = _get_kwargs(
        kind=kind,
        missing_only=missing_only,
        cutoff_unmet=cutoff_unmet,
        page=page,
        page_size=page_size,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
    kind: None | str | Unset = UNSET,
    missing_only: bool | Unset = False,
    cutoff_unmet: bool | Unset = False,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> HTTPValidationError | PageEnvelopeWantedTitleResponse | Problem | None:
    """Read Wanted Titles

     The wanted items counted per title, in the same order.

    Args:
        kind (None | str | Unset):
        missing_only (bool | Unset):  Default: False.
        cutoff_unmet (bool | Unset):  Default: False.
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | PageEnvelopeWantedTitleResponse | Problem
    """

    return sync_detailed(
        client=client,
        kind=kind,
        missing_only=missing_only,
        cutoff_unmet=cutoff_unmet,
        page=page,
        page_size=page_size,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    kind: None | str | Unset = UNSET,
    missing_only: bool | Unset = False,
    cutoff_unmet: bool | Unset = False,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> Response[HTTPValidationError | PageEnvelopeWantedTitleResponse | Problem]:
    """Read Wanted Titles

     The wanted items counted per title, in the same order.

    Args:
        kind (None | str | Unset):
        missing_only (bool | Unset):  Default: False.
        cutoff_unmet (bool | Unset):  Default: False.
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | PageEnvelopeWantedTitleResponse | Problem]
    """

    kwargs = _get_kwargs(
        kind=kind,
        missing_only=missing_only,
        cutoff_unmet=cutoff_unmet,
        page=page,
        page_size=page_size,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    kind: None | str | Unset = UNSET,
    missing_only: bool | Unset = False,
    cutoff_unmet: bool | Unset = False,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> HTTPValidationError | PageEnvelopeWantedTitleResponse | Problem | None:
    """Read Wanted Titles

     The wanted items counted per title, in the same order.

    Args:
        kind (None | str | Unset):
        missing_only (bool | Unset):  Default: False.
        cutoff_unmet (bool | Unset):  Default: False.
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | PageEnvelopeWantedTitleResponse | Problem
    """

    return (
        await asyncio_detailed(
            client=client,
            kind=kind,
            missing_only=missing_only,
            cutoff_unmet=cutoff_unmet,
            page=page,
            page_size=page_size,
        )
    ).parsed
