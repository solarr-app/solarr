from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...models.requestable_part_item_response import RequestablePartItemResponse
from ...types import UNSET, Response


def _get_kwargs(
    kind: str,
    namespace: str,
    value: str,
    part_key: str,
) -> dict[str, Any]:

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/requests/titles/{kind}/{namespace}/{value}/parts/{part_key}/items".format(
            kind=quote(str(kind), safe=""),
            namespace=quote(str(namespace), safe=""),
            value=quote(str(value), safe=""),
            part_key=quote(str(part_key), safe=""),
        ),
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | Problem | list[RequestablePartItemResponse] | None:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in _response_200:
            response_200_item = RequestablePartItemResponse.from_dict(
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

    if response.status_code == 503:
        response_503 = Problem.from_dict(response.json())

        return response_503

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[
    HTTPValidationError | Problem | Problem | list[RequestablePartItemResponse]
]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    kind: str,
    namespace: str,
    value: str,
    part_key: str,
    *,
    client: AuthenticatedClient,
) -> Response[
    HTTPValidationError | Problem | Problem | list[RequestablePartItemResponse]
]:
    """List Requestable Part Items

     Items inside one requestable part, fetched on demand.

    Args:
        kind (str):
        namespace (str):
        value (str):
        part_key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | list[RequestablePartItemResponse]]
    """

    kwargs = _get_kwargs(
        kind=kind,
        namespace=namespace,
        value=value,
        part_key=part_key,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    kind: str,
    namespace: str,
    value: str,
    part_key: str,
    *,
    client: AuthenticatedClient,
) -> HTTPValidationError | Problem | Problem | list[RequestablePartItemResponse] | None:
    """List Requestable Part Items

     Items inside one requestable part, fetched on demand.

    Args:
        kind (str):
        namespace (str):
        value (str):
        part_key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | list[RequestablePartItemResponse]
    """

    return sync_detailed(
        kind=kind,
        namespace=namespace,
        value=value,
        part_key=part_key,
        client=client,
    ).parsed


async def asyncio_detailed(
    kind: str,
    namespace: str,
    value: str,
    part_key: str,
    *,
    client: AuthenticatedClient,
) -> Response[
    HTTPValidationError | Problem | Problem | list[RequestablePartItemResponse]
]:
    """List Requestable Part Items

     Items inside one requestable part, fetched on demand.

    Args:
        kind (str):
        namespace (str):
        value (str):
        part_key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | list[RequestablePartItemResponse]]
    """

    kwargs = _get_kwargs(
        kind=kind,
        namespace=namespace,
        value=value,
        part_key=part_key,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    kind: str,
    namespace: str,
    value: str,
    part_key: str,
    *,
    client: AuthenticatedClient,
) -> HTTPValidationError | Problem | Problem | list[RequestablePartItemResponse] | None:
    """List Requestable Part Items

     Items inside one requestable part, fetched on demand.

    Args:
        kind (str):
        namespace (str):
        value (str):
        part_key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | list[RequestablePartItemResponse]
    """

    return (
        await asyncio_detailed(
            kind=kind,
            namespace=namespace,
            value=value,
            part_key=part_key,
            client=client,
        )
    ).parsed
