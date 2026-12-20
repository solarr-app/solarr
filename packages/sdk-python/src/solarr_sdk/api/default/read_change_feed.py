from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.problem import Problem
from ...types import UNSET, Response


def _get_kwargs() -> dict[str, Any]:

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/events",
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Any | Problem | None:
    if response.status_code == 200:
        response_200 = cast(Any, None)
        return response_200

    if response.status_code == 401:
        response_401 = Problem.from_dict(response.json())

        return response_401

    if response.status_code == 403:
        response_403 = Problem.from_dict(response.json())

        return response_403

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[Any | Problem]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
) -> Response[Any | Problem]:
    """Read Change Feed

     Server-sent notices that a scope of a reader's cache has gone stale.

    One connection per authenticated client, for every page it will ever
    show: a per-page subscription would open and close a stream on every
    navigation and lose the notices in between.

    The stream carries no rows. What it says is which read to ask again, in
    the client's own cache vocabulary, so the browser does no interpretation
    and the host keeps one account of every document (ADR-0037).

    Declared as a generator of the event model rather than assembled by
    hand, so the framing, the idle keepalive comment and the no-buffering
    headers are the transport's and the operation appears in OpenAPI as the
    stream it is — which is what makes the generated client able to read it.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Any | Problem]
    """

    kwargs = _get_kwargs()

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
) -> Any | Problem | None:
    """Read Change Feed

     Server-sent notices that a scope of a reader's cache has gone stale.

    One connection per authenticated client, for every page it will ever
    show: a per-page subscription would open and close a stream on every
    navigation and lose the notices in between.

    The stream carries no rows. What it says is which read to ask again, in
    the client's own cache vocabulary, so the browser does no interpretation
    and the host keeps one account of every document (ADR-0037).

    Declared as a generator of the event model rather than assembled by
    hand, so the framing, the idle keepalive comment and the no-buffering
    headers are the transport's and the operation appears in OpenAPI as the
    stream it is — which is what makes the generated client able to read it.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Any | Problem
    """

    return sync_detailed(
        client=client,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
) -> Response[Any | Problem]:
    """Read Change Feed

     Server-sent notices that a scope of a reader's cache has gone stale.

    One connection per authenticated client, for every page it will ever
    show: a per-page subscription would open and close a stream on every
    navigation and lose the notices in between.

    The stream carries no rows. What it says is which read to ask again, in
    the client's own cache vocabulary, so the browser does no interpretation
    and the host keeps one account of every document (ADR-0037).

    Declared as a generator of the event model rather than assembled by
    hand, so the framing, the idle keepalive comment and the no-buffering
    headers are the transport's and the operation appears in OpenAPI as the
    stream it is — which is what makes the generated client able to read it.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Any | Problem]
    """

    kwargs = _get_kwargs()

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
) -> Any | Problem | None:
    """Read Change Feed

     Server-sent notices that a scope of a reader's cache has gone stale.

    One connection per authenticated client, for every page it will ever
    show: a per-page subscription would open and close a stream on every
    navigation and lose the notices in between.

    The stream carries no rows. What it says is which read to ask again, in
    the client's own cache vocabulary, so the browser does no interpretation
    and the host keeps one account of every document (ADR-0037).

    Declared as a generator of the event model rather than assembled by
    hand, so the framing, the idle keepalive comment and the no-buffering
    headers are the transport's and the operation appears in OpenAPI as the
    stream it is — which is what makes the generated client able to read it.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Any | Problem
    """

    return (
        await asyncio_detailed(
            client=client,
        )
    ).parsed
