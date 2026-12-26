from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.add_target_body import AddTargetBody
from ...models.added_target_response import AddedTargetResponse
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...types import UNSET, Response


def _get_kwargs(
    *,
    body: AddTargetBody,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/api/v1/library",
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> AddedTargetResponse | HTTPValidationError | Problem | Problem | str | None:
    if response.status_code == 200:
        response_200 = AddedTargetResponse.from_dict(response.json())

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

    if response.status_code == 413:
        response_413 = response.text
        return response_413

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

    if response.status_code == 502:
        response_502 = Problem.from_dict(response.json())

        return response_502

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[AddedTargetResponse | HTTPValidationError | Problem | Problem | str]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    body: AddTargetBody,
) -> Response[AddedTargetResponse | HTTPValidationError | Problem | Problem | str]:
    """Add Library Target

     Add one discovered title. Repeating the request is not an error.

    A create answers 201; the same identifier added again answers 200 with
    the target it already has, so a client that lost the first response can
    retry instead of guessing whether its write landed.

    Args:
        body (AddTargetBody): Add one discovered title, by the identifier discovery answered with.

            The identifier rather than a candidate document: the host looks the title up
            again before it writes, so a client cannot persist a stale or edited summary,
            and repeating the same body is the same request (``discovery.py``).

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[AddedTargetResponse | HTTPValidationError | Problem | Problem | str]
    """

    kwargs = _get_kwargs(
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
    body: AddTargetBody,
) -> AddedTargetResponse | HTTPValidationError | Problem | Problem | str | None:
    """Add Library Target

     Add one discovered title. Repeating the request is not an error.

    A create answers 201; the same identifier added again answers 200 with
    the target it already has, so a client that lost the first response can
    retry instead of guessing whether its write landed.

    Args:
        body (AddTargetBody): Add one discovered title, by the identifier discovery answered with.

            The identifier rather than a candidate document: the host looks the title up
            again before it writes, so a client cannot persist a stale or edited summary,
            and repeating the same body is the same request (``discovery.py``).

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        AddedTargetResponse | HTTPValidationError | Problem | Problem | str
    """

    return sync_detailed(
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    body: AddTargetBody,
) -> Response[AddedTargetResponse | HTTPValidationError | Problem | Problem | str]:
    """Add Library Target

     Add one discovered title. Repeating the request is not an error.

    A create answers 201; the same identifier added again answers 200 with
    the target it already has, so a client that lost the first response can
    retry instead of guessing whether its write landed.

    Args:
        body (AddTargetBody): Add one discovered title, by the identifier discovery answered with.

            The identifier rather than a candidate document: the host looks the title up
            again before it writes, so a client cannot persist a stale or edited summary,
            and repeating the same body is the same request (``discovery.py``).

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[AddedTargetResponse | HTTPValidationError | Problem | Problem | str]
    """

    kwargs = _get_kwargs(
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    body: AddTargetBody,
) -> AddedTargetResponse | HTTPValidationError | Problem | Problem | str | None:
    """Add Library Target

     Add one discovered title. Repeating the request is not an error.

    A create answers 201; the same identifier added again answers 200 with
    the target it already has, so a client that lost the first response can
    retry instead of guessing whether its write landed.

    Args:
        body (AddTargetBody): Add one discovered title, by the identifier discovery answered with.

            The identifier rather than a candidate document: the host looks the title up
            again before it writes, so a client cannot persist a stale or edited summary,
            and repeating the same body is the same request (``discovery.py``).

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        AddedTargetResponse | HTTPValidationError | Problem | Problem | str
    """

    return (
        await asyncio_detailed(
            client=client,
            body=body,
        )
    ).parsed
