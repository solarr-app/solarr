from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...types import UNSET, Response


def _get_kwargs(
    namespace: str,
    identifier: str,
) -> dict[str, Any]:

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/metadata/{namespace}/{identifier}/poster".format(
            namespace=quote(str(namespace), safe=""),
            identifier=quote(str(identifier), safe=""),
        ),
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | None:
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

    if response.status_code == 502:
        response_502 = Problem.from_dict(response.json())

        return response_502

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[HTTPValidationError | Problem]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    namespace: str,
    identifier: str,
    *,
    client: AuthenticatedClient,
) -> Response[HTTPValidationError | Problem]:
    """Read Metadata Poster

     The cover art for one discovered title, served by this host.

    The browser is never handed a provider's own URL (ADR-0038). It asks
    for the identifier it already has, and this host resolves that through
    the configured provider, fetches the image once and serves the bytes
    from its own cache.

    A day rather than forever: a candidate is not yet a library fact, and
    the identifier is stable while the artwork behind it is a provider's to
    replace.

    Args:
        namespace (str):
        identifier (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem]
    """

    kwargs = _get_kwargs(
        namespace=namespace,
        identifier=identifier,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    namespace: str,
    identifier: str,
    *,
    client: AuthenticatedClient,
) -> HTTPValidationError | Problem | None:
    """Read Metadata Poster

     The cover art for one discovered title, served by this host.

    The browser is never handed a provider's own URL (ADR-0038). It asks
    for the identifier it already has, and this host resolves that through
    the configured provider, fetches the image once and serves the bytes
    from its own cache.

    A day rather than forever: a candidate is not yet a library fact, and
    the identifier is stable while the artwork behind it is a provider's to
    replace.

    Args:
        namespace (str):
        identifier (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem
    """

    return sync_detailed(
        namespace=namespace,
        identifier=identifier,
        client=client,
    ).parsed


async def asyncio_detailed(
    namespace: str,
    identifier: str,
    *,
    client: AuthenticatedClient,
) -> Response[HTTPValidationError | Problem]:
    """Read Metadata Poster

     The cover art for one discovered title, served by this host.

    The browser is never handed a provider's own URL (ADR-0038). It asks
    for the identifier it already has, and this host resolves that through
    the configured provider, fetches the image once and serves the bytes
    from its own cache.

    A day rather than forever: a candidate is not yet a library fact, and
    the identifier is stable while the artwork behind it is a provider's to
    replace.

    Args:
        namespace (str):
        identifier (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem]
    """

    kwargs = _get_kwargs(
        namespace=namespace,
        identifier=identifier,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    namespace: str,
    identifier: str,
    *,
    client: AuthenticatedClient,
) -> HTTPValidationError | Problem | None:
    """Read Metadata Poster

     The cover art for one discovered title, served by this host.

    The browser is never handed a provider's own URL (ADR-0038). It asks
    for the identifier it already has, and this host resolves that through
    the configured provider, fetches the image once and serves the bytes
    from its own cache.

    A day rather than forever: a candidate is not yet a library fact, and
    the identifier is stable while the artwork behind it is a provider's to
    replace.

    Args:
        namespace (str):
        identifier (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem
    """

    return (
        await asyncio_detailed(
            namespace=namespace,
            identifier=identifier,
            client=client,
        )
    ).parsed
