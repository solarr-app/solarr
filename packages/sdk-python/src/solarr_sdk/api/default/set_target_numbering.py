from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.numbering_body import NumberingBody
from ...models.problem import Problem
from ...models.target_row_response import TargetRowResponse
from ...types import UNSET, Response


def _get_kwargs(
    owner: str,
    key: str,
    *,
    body: NumberingBody,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "put",
        "url": "/api/v1/library/{owner}/{key}/numbering".format(
            owner=quote(str(owner), safe=""),
            key=quote(str(key), safe=""),
        ),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | Problem | TargetRowResponse | str | None:
    if response.status_code == 200:
        response_200 = TargetRowResponse.from_dict(response.json())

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

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[HTTPValidationError | Problem | Problem | TargetRowResponse | str]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    owner: str,
    key: str,
    *,
    client: AuthenticatedClient,
    body: NumberingBody,
) -> Response[HTTPValidationError | Problem | Problem | TargetRowResponse | str]:
    """Set Target Numbering

     Set how release and file names number a title's items (ADR-0098).

    Searches, matching and the names of files imported or organized from
    then on follow it; no file is renamed here. Answered with the
    ``readTarget`` document. A target whose media type has no such choice
    (a movie) refuses the write.

    Args:
        owner (str):
        key (str):
        body (NumberingBody): How release and file names number a title's items (ADR-0098).

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | TargetRowResponse | str]
    """

    kwargs = _get_kwargs(
        owner=owner,
        key=key,
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    owner: str,
    key: str,
    *,
    client: AuthenticatedClient,
    body: NumberingBody,
) -> HTTPValidationError | Problem | Problem | TargetRowResponse | str | None:
    """Set Target Numbering

     Set how release and file names number a title's items (ADR-0098).

    Searches, matching and the names of files imported or organized from
    then on follow it; no file is renamed here. Answered with the
    ``readTarget`` document. A target whose media type has no such choice
    (a movie) refuses the write.

    Args:
        owner (str):
        key (str):
        body (NumberingBody): How release and file names number a title's items (ADR-0098).

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | TargetRowResponse | str
    """

    return sync_detailed(
        owner=owner,
        key=key,
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    owner: str,
    key: str,
    *,
    client: AuthenticatedClient,
    body: NumberingBody,
) -> Response[HTTPValidationError | Problem | Problem | TargetRowResponse | str]:
    """Set Target Numbering

     Set how release and file names number a title's items (ADR-0098).

    Searches, matching and the names of files imported or organized from
    then on follow it; no file is renamed here. Answered with the
    ``readTarget`` document. A target whose media type has no such choice
    (a movie) refuses the write.

    Args:
        owner (str):
        key (str):
        body (NumberingBody): How release and file names number a title's items (ADR-0098).

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | TargetRowResponse | str]
    """

    kwargs = _get_kwargs(
        owner=owner,
        key=key,
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    owner: str,
    key: str,
    *,
    client: AuthenticatedClient,
    body: NumberingBody,
) -> HTTPValidationError | Problem | Problem | TargetRowResponse | str | None:
    """Set Target Numbering

     Set how release and file names number a title's items (ADR-0098).

    Searches, matching and the names of files imported or organized from
    then on follow it; no file is renamed here. Answered with the
    ``readTarget`` document. A target whose media type has no such choice
    (a movie) refuses the write.

    Args:
        owner (str):
        key (str):
        body (NumberingBody): How release and file names number a title's items (ADR-0098).

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | TargetRowResponse | str
    """

    return (
        await asyncio_detailed(
            owner=owner,
            key=key,
            client=client,
            body=body,
        )
    ).parsed
