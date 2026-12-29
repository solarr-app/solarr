from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.monitoring_body import MonitoringBody
from ...models.monitoring_response import MonitoringResponse
from ...models.problem import Problem
from ...types import UNSET, Response


def _get_kwargs(
    owner: str,
    key: str,
    *,
    body: MonitoringBody,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "put",
        "url": "/api/v1/library/{owner}/{key}/monitoring".format(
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
) -> HTTPValidationError | Problem | MonitoringResponse | Problem | str | None:
    if response.status_code == 200:
        response_200 = MonitoringResponse.from_dict(response.json())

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
) -> Response[HTTPValidationError | Problem | MonitoringResponse | Problem | str]:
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
    body: MonitoringBody,
) -> Response[HTTPValidationError | Problem | MonitoringResponse | Problem | str]:
    """Set Target Monitoring

     Edit what the host watches for one target and its items.

    Answered with the same joined document ``readTarget`` returns, so a
    client applies one response rather than re-reading the page it just
    edited. Item keys are checked against the target's own items first: a
    typo that silently recorded monitoring for an item that does not exist
    would be invisible until the upgrade loop failed to explain itself.

    Args:
        owner (str):
        key (str):
        body (MonitoringBody): What the host should watch for one target, and for which of its
            items.

            Both fields are optional and both default to saying nothing: omitting
            ``monitored`` edits only the items named, and omitting ``items`` edits only
            the target. That is what makes repeating a request a no-op rather than a
            silent reset of whatever the body did not mention.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | MonitoringResponse | Problem | str]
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
    body: MonitoringBody,
) -> HTTPValidationError | Problem | MonitoringResponse | Problem | str | None:
    """Set Target Monitoring

     Edit what the host watches for one target and its items.

    Answered with the same joined document ``readTarget`` returns, so a
    client applies one response rather than re-reading the page it just
    edited. Item keys are checked against the target's own items first: a
    typo that silently recorded monitoring for an item that does not exist
    would be invisible until the upgrade loop failed to explain itself.

    Args:
        owner (str):
        key (str):
        body (MonitoringBody): What the host should watch for one target, and for which of its
            items.

            Both fields are optional and both default to saying nothing: omitting
            ``monitored`` edits only the items named, and omitting ``items`` edits only
            the target. That is what makes repeating a request a no-op rather than a
            silent reset of whatever the body did not mention.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | MonitoringResponse | Problem | str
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
    body: MonitoringBody,
) -> Response[HTTPValidationError | Problem | MonitoringResponse | Problem | str]:
    """Set Target Monitoring

     Edit what the host watches for one target and its items.

    Answered with the same joined document ``readTarget`` returns, so a
    client applies one response rather than re-reading the page it just
    edited. Item keys are checked against the target's own items first: a
    typo that silently recorded monitoring for an item that does not exist
    would be invisible until the upgrade loop failed to explain itself.

    Args:
        owner (str):
        key (str):
        body (MonitoringBody): What the host should watch for one target, and for which of its
            items.

            Both fields are optional and both default to saying nothing: omitting
            ``monitored`` edits only the items named, and omitting ``items`` edits only
            the target. That is what makes repeating a request a no-op rather than a
            silent reset of whatever the body did not mention.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | MonitoringResponse | Problem | str]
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
    body: MonitoringBody,
) -> HTTPValidationError | Problem | MonitoringResponse | Problem | str | None:
    """Set Target Monitoring

     Edit what the host watches for one target and its items.

    Answered with the same joined document ``readTarget`` returns, so a
    client applies one response rather than re-reading the page it just
    edited. Item keys are checked against the target's own items first: a
    typo that silently recorded monitoring for an item that does not exist
    would be invisible until the upgrade loop failed to explain itself.

    Args:
        owner (str):
        key (str):
        body (MonitoringBody): What the host should watch for one target, and for which of its
            items.

            Both fields are optional and both default to saying nothing: omitting
            ``monitored`` edits only the items named, and omitting ``items`` edits only
            the target. That is what makes repeating a request a no-op rather than a
            silent reset of whatever the body did not mention.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | MonitoringResponse | Problem | str
    """

    return (
        await asyncio_detailed(
            owner=owner,
            key=key,
            client=client,
            body=body,
        )
    ).parsed
