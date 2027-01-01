from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.library_resolve_response import LibraryResolveResponse
from ...models.problem import Problem
from ...types import UNSET, Response


def _get_kwargs(
    *,
    kind: str,
    namespace: str,
    value: str,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    params["kind"] = kind

    params["namespace"] = namespace

    params["value"] = value

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/library/resolve",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | LibraryResolveResponse | Problem | None:
    if response.status_code == 200:
        response_200 = LibraryResolveResponse.from_dict(response.json())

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

    if response.status_code == 503:
        response_503 = Problem.from_dict(response.json())

        return response_503

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[HTTPValidationError | Problem | LibraryResolveResponse | Problem]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    kind: str,
    namespace: str,
    value: str,
) -> Response[HTTPValidationError | Problem | LibraryResolveResponse | Problem]:
    """Resolve Library Title

     Resolve one external identifier to native identity, held target, and refusals.

    Args:
        kind (str):
        namespace (str):
        value (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | LibraryResolveResponse | Problem]
    """

    kwargs = _get_kwargs(
        kind=kind,
        namespace=namespace,
        value=value,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
    kind: str,
    namespace: str,
    value: str,
) -> HTTPValidationError | Problem | LibraryResolveResponse | Problem | None:
    """Resolve Library Title

     Resolve one external identifier to native identity, held target, and refusals.

    Args:
        kind (str):
        namespace (str):
        value (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | LibraryResolveResponse | Problem
    """

    return sync_detailed(
        client=client,
        kind=kind,
        namespace=namespace,
        value=value,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    kind: str,
    namespace: str,
    value: str,
) -> Response[HTTPValidationError | Problem | LibraryResolveResponse | Problem]:
    """Resolve Library Title

     Resolve one external identifier to native identity, held target, and refusals.

    Args:
        kind (str):
        namespace (str):
        value (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | LibraryResolveResponse | Problem]
    """

    kwargs = _get_kwargs(
        kind=kind,
        namespace=namespace,
        value=value,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    kind: str,
    namespace: str,
    value: str,
) -> HTTPValidationError | Problem | LibraryResolveResponse | Problem | None:
    """Resolve Library Title

     Resolve one external identifier to native identity, held target, and refusals.

    Args:
        kind (str):
        namespace (str):
        value (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | LibraryResolveResponse | Problem
    """

    return (
        await asyncio_detailed(
            client=client,
            kind=kind,
            namespace=namespace,
            value=value,
        )
    ).parsed
