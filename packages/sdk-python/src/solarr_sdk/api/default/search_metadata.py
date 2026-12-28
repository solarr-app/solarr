from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...models.search_answer_response import SearchAnswerResponse
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    query: str,
    kind: None | str | Unset = UNSET,
    limit: int | Unset = 20,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    params["query"] = query

    json_kind: None | str | Unset
    if isinstance(kind, Unset):
        json_kind = UNSET
    else:
        json_kind = kind
    params["kind"] = json_kind

    params["limit"] = limit

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/metadata/search",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | Problem | SearchAnswerResponse | None:
    if response.status_code == 200:
        response_200 = SearchAnswerResponse.from_dict(response.json())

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
) -> Response[HTTPValidationError | Problem | Problem | SearchAnswerResponse]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    query: str,
    kind: None | str | Unset = UNSET,
    limit: int | Unset = 20,
) -> Response[HTTPValidationError | Problem | Problem | SearchAnswerResponse]:
    """Search Metadata

     One search across the media kinds this host can add.

    ``kind`` narrows the search; omitting it is the unified question, which
    leaves audiobooks out, and
    the answer names any kind that could not be searched rather than
    letting a missing provider read as "nothing matched".

    Args:
        query (str):
        kind (None | str | Unset):
        limit (int | Unset):  Default: 20.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | SearchAnswerResponse]
    """

    kwargs = _get_kwargs(
        query=query,
        kind=kind,
        limit=limit,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
    query: str,
    kind: None | str | Unset = UNSET,
    limit: int | Unset = 20,
) -> HTTPValidationError | Problem | Problem | SearchAnswerResponse | None:
    """Search Metadata

     One search across the media kinds this host can add.

    ``kind`` narrows the search; omitting it is the unified question, which
    leaves audiobooks out, and
    the answer names any kind that could not be searched rather than
    letting a missing provider read as "nothing matched".

    Args:
        query (str):
        kind (None | str | Unset):
        limit (int | Unset):  Default: 20.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | SearchAnswerResponse
    """

    return sync_detailed(
        client=client,
        query=query,
        kind=kind,
        limit=limit,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    query: str,
    kind: None | str | Unset = UNSET,
    limit: int | Unset = 20,
) -> Response[HTTPValidationError | Problem | Problem | SearchAnswerResponse]:
    """Search Metadata

     One search across the media kinds this host can add.

    ``kind`` narrows the search; omitting it is the unified question, which
    leaves audiobooks out, and
    the answer names any kind that could not be searched rather than
    letting a missing provider read as "nothing matched".

    Args:
        query (str):
        kind (None | str | Unset):
        limit (int | Unset):  Default: 20.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | SearchAnswerResponse]
    """

    kwargs = _get_kwargs(
        query=query,
        kind=kind,
        limit=limit,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    query: str,
    kind: None | str | Unset = UNSET,
    limit: int | Unset = 20,
) -> HTTPValidationError | Problem | Problem | SearchAnswerResponse | None:
    """Search Metadata

     One search across the media kinds this host can add.

    ``kind`` narrows the search; omitting it is the unified question, which
    leaves audiobooks out, and
    the answer names any kind that could not be searched rather than
    letting a missing provider read as "nothing matched".

    Args:
        query (str):
        kind (None | str | Unset):
        limit (int | Unset):  Default: 20.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | SearchAnswerResponse
    """

    return (
        await asyncio_detailed(
            client=client,
            query=query,
            kind=kind,
            limit=limit,
        )
    ).parsed
