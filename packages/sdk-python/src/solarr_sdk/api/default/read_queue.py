from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.page_envelope_queue_row_response import PageEnvelopeQueueRowResponse
from ...models.problem import Problem
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    state: list[str] | None | Unset = UNSET,
    target: None | str | Unset = UNSET,
    current: bool | Unset = False,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    json_state: list[str] | None | Unset
    if isinstance(state, Unset):
        json_state = UNSET
    elif isinstance(state, list):
        json_state = state

    else:
        json_state = state
    params["state"] = json_state

    json_target: None | str | Unset
    if isinstance(target, Unset):
        json_target = UNSET
    else:
        json_target = target
    params["target"] = json_target

    params["current"] = current

    params["page"] = page

    params["page_size"] = page_size

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/queue",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | PageEnvelopeQueueRowResponse | Problem | None:
    if response.status_code == 200:
        response_200 = PageEnvelopeQueueRowResponse.from_dict(response.json())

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
) -> Response[HTTPValidationError | Problem | PageEnvelopeQueueRowResponse | Problem]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    state: list[str] | None | Unset = UNSET,
    target: None | str | Unset = UNSET,
    current: bool | Unset = False,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> Response[HTTPValidationError | Problem | PageEnvelopeQueueRowResponse | Problem]:
    """Read Queue

     The durable queue, newest first, filtered and paged.

    ``state`` may repeat: the Downloads page opens on work still in flight
    or needing attention (``grabbed`` and ``failed`` with ``current``), and
    filtering here rather than in the browser keeps the total and the
    pages truthful. ``current`` drops failed searches that grabbed nothing
    and failures whose items were all grabbed again since.

    Args:
        state (list[str] | None | Unset):
        target (None | str | Unset):
        current (bool | Unset):  Default: False.
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | PageEnvelopeQueueRowResponse | Problem]
    """

    kwargs = _get_kwargs(
        state=state,
        target=target,
        current=current,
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
    state: list[str] | None | Unset = UNSET,
    target: None | str | Unset = UNSET,
    current: bool | Unset = False,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> HTTPValidationError | Problem | PageEnvelopeQueueRowResponse | Problem | None:
    """Read Queue

     The durable queue, newest first, filtered and paged.

    ``state`` may repeat: the Downloads page opens on work still in flight
    or needing attention (``grabbed`` and ``failed`` with ``current``), and
    filtering here rather than in the browser keeps the total and the
    pages truthful. ``current`` drops failed searches that grabbed nothing
    and failures whose items were all grabbed again since.

    Args:
        state (list[str] | None | Unset):
        target (None | str | Unset):
        current (bool | Unset):  Default: False.
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | PageEnvelopeQueueRowResponse | Problem
    """

    return sync_detailed(
        client=client,
        state=state,
        target=target,
        current=current,
        page=page,
        page_size=page_size,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    state: list[str] | None | Unset = UNSET,
    target: None | str | Unset = UNSET,
    current: bool | Unset = False,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> Response[HTTPValidationError | Problem | PageEnvelopeQueueRowResponse | Problem]:
    """Read Queue

     The durable queue, newest first, filtered and paged.

    ``state`` may repeat: the Downloads page opens on work still in flight
    or needing attention (``grabbed`` and ``failed`` with ``current``), and
    filtering here rather than in the browser keeps the total and the
    pages truthful. ``current`` drops failed searches that grabbed nothing
    and failures whose items were all grabbed again since.

    Args:
        state (list[str] | None | Unset):
        target (None | str | Unset):
        current (bool | Unset):  Default: False.
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | PageEnvelopeQueueRowResponse | Problem]
    """

    kwargs = _get_kwargs(
        state=state,
        target=target,
        current=current,
        page=page,
        page_size=page_size,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    state: list[str] | None | Unset = UNSET,
    target: None | str | Unset = UNSET,
    current: bool | Unset = False,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> HTTPValidationError | Problem | PageEnvelopeQueueRowResponse | Problem | None:
    """Read Queue

     The durable queue, newest first, filtered and paged.

    ``state`` may repeat: the Downloads page opens on work still in flight
    or needing attention (``grabbed`` and ``failed`` with ``current``), and
    filtering here rather than in the browser keeps the total and the
    pages truthful. ``current`` drops failed searches that grabbed nothing
    and failures whose items were all grabbed again since.

    Args:
        state (list[str] | None | Unset):
        target (None | str | Unset):
        current (bool | Unset):  Default: False.
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | PageEnvelopeQueueRowResponse | Problem
    """

    return (
        await asyncio_detailed(
            client=client,
            state=state,
            target=target,
            current=current,
            page=page,
            page_size=page_size,
        )
    ).parsed
