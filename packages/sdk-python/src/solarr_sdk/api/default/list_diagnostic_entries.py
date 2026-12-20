from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.diagnostic_entry_page_response import DiagnosticEntryPageResponse
from ...models.entry_level import EntryLevel, check_entry_level
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    level: EntryLevel | Unset = UNSET,
    component: None | str | Unset = UNSET,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    json_level: str | Unset = UNSET
    if not isinstance(level, Unset):
        json_level = level

    params["level"] = json_level

    json_component: None | str | Unset
    if isinstance(component, Unset):
        json_component = UNSET
    else:
        json_component = component
    params["component"] = json_component

    params["page"] = page

    params["page_size"] = page_size

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/diagnostics/entries",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> DiagnosticEntryPageResponse | HTTPValidationError | Problem | None:
    if response.status_code == 200:
        response_200 = DiagnosticEntryPageResponse.from_dict(response.json())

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
) -> Response[DiagnosticEntryPageResponse | HTTPValidationError | Problem]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    level: EntryLevel | Unset = UNSET,
    component: None | str | Unset = UNSET,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> Response[DiagnosticEntryPageResponse | HTTPValidationError | Problem]:
    """Diagnostic Entries

     Redacted host log entries, newest first, filtered and paged.

    Args:
        level (EntryLevel | Unset):
        component (None | str | Unset):
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[DiagnosticEntryPageResponse | HTTPValidationError | Problem]
    """

    kwargs = _get_kwargs(
        level=level,
        component=component,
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
    level: EntryLevel | Unset = UNSET,
    component: None | str | Unset = UNSET,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> DiagnosticEntryPageResponse | HTTPValidationError | Problem | None:
    """Diagnostic Entries

     Redacted host log entries, newest first, filtered and paged.

    Args:
        level (EntryLevel | Unset):
        component (None | str | Unset):
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        DiagnosticEntryPageResponse | HTTPValidationError | Problem
    """

    return sync_detailed(
        client=client,
        level=level,
        component=component,
        page=page,
        page_size=page_size,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    level: EntryLevel | Unset = UNSET,
    component: None | str | Unset = UNSET,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> Response[DiagnosticEntryPageResponse | HTTPValidationError | Problem]:
    """Diagnostic Entries

     Redacted host log entries, newest first, filtered and paged.

    Args:
        level (EntryLevel | Unset):
        component (None | str | Unset):
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[DiagnosticEntryPageResponse | HTTPValidationError | Problem]
    """

    kwargs = _get_kwargs(
        level=level,
        component=component,
        page=page,
        page_size=page_size,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    level: EntryLevel | Unset = UNSET,
    component: None | str | Unset = UNSET,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> DiagnosticEntryPageResponse | HTTPValidationError | Problem | None:
    """Diagnostic Entries

     Redacted host log entries, newest first, filtered and paged.

    Args:
        level (EntryLevel | Unset):
        component (None | str | Unset):
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        DiagnosticEntryPageResponse | HTTPValidationError | Problem
    """

    return (
        await asyncio_detailed(
            client=client,
            level=level,
            component=component,
            page=page,
            page_size=page_size,
        )
    ).parsed
