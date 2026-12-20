import datetime
from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.calendar_window_response import CalendarWindowResponse
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    start: datetime.date,
    end: datetime.date,
    kind: None | str | Unset = UNSET,
    monitored: bool | None | Unset = UNSET,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    json_start = start.isoformat()
    params["start"] = json_start

    json_end = end.isoformat()
    params["end"] = json_end

    json_kind: None | str | Unset
    if isinstance(kind, Unset):
        json_kind = UNSET
    else:
        json_kind = kind
    params["kind"] = json_kind

    json_monitored: bool | None | Unset
    if isinstance(monitored, Unset):
        json_monitored = UNSET
    else:
        json_monitored = monitored
    params["monitored"] = json_monitored

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/calendar",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> CalendarWindowResponse | HTTPValidationError | Problem | Problem | None:
    if response.status_code == 200:
        response_200 = CalendarWindowResponse.from_dict(response.json())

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
) -> Response[CalendarWindowResponse | HTTPValidationError | Problem | Problem]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    start: datetime.date,
    end: datetime.date,
    kind: None | str | Unset = UNSET,
    monitored: bool | None | Unset = UNSET,
) -> Response[CalendarWindowResponse | HTTPValidationError | Problem | Problem]:
    """Read Calendar

     Everything dated inside an inclusive window, earliest first.

    The window is required rather than defaulted: a calendar without one is
    a request for every date the library holds, which is the unbounded
    answer this surface exists to refuse.

    Args:
        start (datetime.date):
        end (datetime.date):
        kind (None | str | Unset):
        monitored (bool | None | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[CalendarWindowResponse | HTTPValidationError | Problem | Problem]
    """

    kwargs = _get_kwargs(
        start=start,
        end=end,
        kind=kind,
        monitored=monitored,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
    start: datetime.date,
    end: datetime.date,
    kind: None | str | Unset = UNSET,
    monitored: bool | None | Unset = UNSET,
) -> CalendarWindowResponse | HTTPValidationError | Problem | Problem | None:
    """Read Calendar

     Everything dated inside an inclusive window, earliest first.

    The window is required rather than defaulted: a calendar without one is
    a request for every date the library holds, which is the unbounded
    answer this surface exists to refuse.

    Args:
        start (datetime.date):
        end (datetime.date):
        kind (None | str | Unset):
        monitored (bool | None | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        CalendarWindowResponse | HTTPValidationError | Problem | Problem
    """

    return sync_detailed(
        client=client,
        start=start,
        end=end,
        kind=kind,
        monitored=monitored,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    start: datetime.date,
    end: datetime.date,
    kind: None | str | Unset = UNSET,
    monitored: bool | None | Unset = UNSET,
) -> Response[CalendarWindowResponse | HTTPValidationError | Problem | Problem]:
    """Read Calendar

     Everything dated inside an inclusive window, earliest first.

    The window is required rather than defaulted: a calendar without one is
    a request for every date the library holds, which is the unbounded
    answer this surface exists to refuse.

    Args:
        start (datetime.date):
        end (datetime.date):
        kind (None | str | Unset):
        monitored (bool | None | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[CalendarWindowResponse | HTTPValidationError | Problem | Problem]
    """

    kwargs = _get_kwargs(
        start=start,
        end=end,
        kind=kind,
        monitored=monitored,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    start: datetime.date,
    end: datetime.date,
    kind: None | str | Unset = UNSET,
    monitored: bool | None | Unset = UNSET,
) -> CalendarWindowResponse | HTTPValidationError | Problem | Problem | None:
    """Read Calendar

     Everything dated inside an inclusive window, earliest first.

    The window is required rather than defaulted: a calendar without one is
    a request for every date the library holds, which is the unbounded
    answer this surface exists to refuse.

    Args:
        start (datetime.date):
        end (datetime.date):
        kind (None | str | Unset):
        monitored (bool | None | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        CalendarWindowResponse | HTTPValidationError | Problem | Problem
    """

    return (
        await asyncio_detailed(
            client=client,
            start=start,
            end=end,
            kind=kind,
            monitored=monitored,
        )
    ).parsed
