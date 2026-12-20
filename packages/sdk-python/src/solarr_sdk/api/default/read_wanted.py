from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.page_envelope_wanted_row_response import PageEnvelopeWantedRowResponse
from ...models.problem import Problem
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    kind: None | str | Unset = UNSET,
    missing_only: bool | Unset = False,
    cutoff_unmet: bool | Unset = False,
    target: None | str | Unset = UNSET,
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

    json_target: None | str | Unset
    if isinstance(target, Unset):
        json_target = UNSET
    else:
        json_target = target
    params["target"] = json_target

    params["page"] = page

    params["page_size"] = page_size

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/wanted",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | PageEnvelopeWantedRowResponse | Problem | None:
    if response.status_code == 200:
        response_200 = PageEnvelopeWantedRowResponse.from_dict(response.json())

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
) -> Response[HTTPValidationError | Problem | PageEnvelopeWantedRowResponse | Problem]:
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
    target: None | str | Unset = UNSET,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> Response[HTTPValidationError | Problem | PageEnvelopeWantedRowResponse | Problem]:
    """Read Wanted

     Every item a person should act on, named, explained and paged.

    The monitoring-applied sweep the home counts rather than the raw
    ``/cutoff-unmet`` one: offering work on an unmonitored target would be
    offering work this host will never do. ``missing_only`` leaves only
    items with no file, ``cutoff_unmet`` only those whose file a better one
    should replace, and ``target`` one title's.

    Args:
        kind (None | str | Unset):
        missing_only (bool | Unset):  Default: False.
        cutoff_unmet (bool | Unset):  Default: False.
        target (None | str | Unset):
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | PageEnvelopeWantedRowResponse | Problem]
    """

    kwargs = _get_kwargs(
        kind=kind,
        missing_only=missing_only,
        cutoff_unmet=cutoff_unmet,
        target=target,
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
    target: None | str | Unset = UNSET,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> HTTPValidationError | Problem | PageEnvelopeWantedRowResponse | Problem | None:
    """Read Wanted

     Every item a person should act on, named, explained and paged.

    The monitoring-applied sweep the home counts rather than the raw
    ``/cutoff-unmet`` one: offering work on an unmonitored target would be
    offering work this host will never do. ``missing_only`` leaves only
    items with no file, ``cutoff_unmet`` only those whose file a better one
    should replace, and ``target`` one title's.

    Args:
        kind (None | str | Unset):
        missing_only (bool | Unset):  Default: False.
        cutoff_unmet (bool | Unset):  Default: False.
        target (None | str | Unset):
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | PageEnvelopeWantedRowResponse | Problem
    """

    return sync_detailed(
        client=client,
        kind=kind,
        missing_only=missing_only,
        cutoff_unmet=cutoff_unmet,
        target=target,
        page=page,
        page_size=page_size,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    kind: None | str | Unset = UNSET,
    missing_only: bool | Unset = False,
    cutoff_unmet: bool | Unset = False,
    target: None | str | Unset = UNSET,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> Response[HTTPValidationError | Problem | PageEnvelopeWantedRowResponse | Problem]:
    """Read Wanted

     Every item a person should act on, named, explained and paged.

    The monitoring-applied sweep the home counts rather than the raw
    ``/cutoff-unmet`` one: offering work on an unmonitored target would be
    offering work this host will never do. ``missing_only`` leaves only
    items with no file, ``cutoff_unmet`` only those whose file a better one
    should replace, and ``target`` one title's.

    Args:
        kind (None | str | Unset):
        missing_only (bool | Unset):  Default: False.
        cutoff_unmet (bool | Unset):  Default: False.
        target (None | str | Unset):
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | PageEnvelopeWantedRowResponse | Problem]
    """

    kwargs = _get_kwargs(
        kind=kind,
        missing_only=missing_only,
        cutoff_unmet=cutoff_unmet,
        target=target,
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
    target: None | str | Unset = UNSET,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> HTTPValidationError | Problem | PageEnvelopeWantedRowResponse | Problem | None:
    """Read Wanted

     Every item a person should act on, named, explained and paged.

    The monitoring-applied sweep the home counts rather than the raw
    ``/cutoff-unmet`` one: offering work on an unmonitored target would be
    offering work this host will never do. ``missing_only`` leaves only
    items with no file, ``cutoff_unmet`` only those whose file a better one
    should replace, and ``target`` one title's.

    Args:
        kind (None | str | Unset):
        missing_only (bool | Unset):  Default: False.
        cutoff_unmet (bool | Unset):  Default: False.
        target (None | str | Unset):
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | PageEnvelopeWantedRowResponse | Problem
    """

    return (
        await asyncio_detailed(
            client=client,
            kind=kind,
            missing_only=missing_only,
            cutoff_unmet=cutoff_unmet,
            target=target,
            page=page,
            page_size=page_size,
        )
    ).parsed
