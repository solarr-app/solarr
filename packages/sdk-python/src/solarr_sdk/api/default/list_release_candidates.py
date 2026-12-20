from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...models.release_candidate_response import ReleaseCandidateResponse
from ...types import UNSET, Response


def _get_kwargs(
    *,
    target: str,
    items: list[str],
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    params["target"] = target

    json_items = items

    params["items"] = json_items

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/releases",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | Problem | list[ReleaseCandidateResponse] | None:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in _response_200:
            response_200_item = ReleaseCandidateResponse.from_dict(
                response_200_item_data
            )

            response_200.append(response_200_item)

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
) -> Response[HTTPValidationError | Problem | Problem | list[ReleaseCandidateResponse]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    target: str,
    items: list[str],
) -> Response[HTTPValidationError | Problem | Problem | list[ReleaseCandidateResponse]]:
    """List Release Candidates

     The manual search: what the automatic one would have considered.

    Nothing is grabbed and nothing is recorded — this is the search's
    verdict shown rather than acted on, which is what makes it safe to run
    while looking at a failed acquisition.

    Args:
        target (str):
        items (list[str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | list[ReleaseCandidateResponse]]
    """

    kwargs = _get_kwargs(
        target=target,
        items=items,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
    target: str,
    items: list[str],
) -> HTTPValidationError | Problem | Problem | list[ReleaseCandidateResponse] | None:
    """List Release Candidates

     The manual search: what the automatic one would have considered.

    Nothing is grabbed and nothing is recorded — this is the search's
    verdict shown rather than acted on, which is what makes it safe to run
    while looking at a failed acquisition.

    Args:
        target (str):
        items (list[str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | list[ReleaseCandidateResponse]
    """

    return sync_detailed(
        client=client,
        target=target,
        items=items,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    target: str,
    items: list[str],
) -> Response[HTTPValidationError | Problem | Problem | list[ReleaseCandidateResponse]]:
    """List Release Candidates

     The manual search: what the automatic one would have considered.

    Nothing is grabbed and nothing is recorded — this is the search's
    verdict shown rather than acted on, which is what makes it safe to run
    while looking at a failed acquisition.

    Args:
        target (str):
        items (list[str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | list[ReleaseCandidateResponse]]
    """

    kwargs = _get_kwargs(
        target=target,
        items=items,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    target: str,
    items: list[str],
) -> HTTPValidationError | Problem | Problem | list[ReleaseCandidateResponse] | None:
    """List Release Candidates

     The manual search: what the automatic one would have considered.

    Nothing is grabbed and nothing is recorded — this is the search's
    verdict shown rather than acted on, which is what makes it safe to run
    while looking at a failed acquisition.

    Args:
        target (str):
        items (list[str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | list[ReleaseCandidateResponse]
    """

    return (
        await asyncio_detailed(
            client=client,
            target=target,
            items=items,
        )
    ).parsed
