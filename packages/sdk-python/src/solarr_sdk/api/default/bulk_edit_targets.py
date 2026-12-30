from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.bulk_edit_body import BulkEditBody
from ...models.bulk_edit_response import BulkEditResponse
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...types import UNSET, Response


def _get_kwargs(
    *,
    body: BulkEditBody,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/api/v1/library/bulk-edit",
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> BulkEditResponse | HTTPValidationError | Problem | Problem | str | None:
    if response.status_code == 200:
        response_200 = BulkEditResponse.from_dict(response.json())

        return response_200

    if response.status_code == 401:
        response_401 = Problem.from_dict(response.json())

        return response_401

    if response.status_code == 403:
        response_403 = Problem.from_dict(response.json())

        return response_403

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
) -> Response[BulkEditResponse | HTTPValidationError | Problem | Problem | str]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    body: BulkEditBody,
) -> Response[BulkEditResponse | HTTPValidationError | Problem | Problem | str]:
    """Bulk Edit Targets

     Apply one monitoring value, profile assignment or numbering across a selection.

    Answered with every target's own outcome rather than a status code for
    the batch: a client that asked for forty edits needs to know which of
    them happened, and "207 partial" is not a fact it can render.

    Args:
        body (BulkEditBody): One editorial decision for many targets.

            Every edit is optional and defaults to saying nothing, the same rule
            :class:`MonitoringBody` follows. ``profile`` distinguishes its two absences:
            omitting the field leaves every assignment alone, while sending it as null
            clears the assignments so those targets inherit the default profile again.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[BulkEditResponse | HTTPValidationError | Problem | Problem | str]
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
    body: BulkEditBody,
) -> BulkEditResponse | HTTPValidationError | Problem | Problem | str | None:
    """Bulk Edit Targets

     Apply one monitoring value, profile assignment or numbering across a selection.

    Answered with every target's own outcome rather than a status code for
    the batch: a client that asked for forty edits needs to know which of
    them happened, and "207 partial" is not a fact it can render.

    Args:
        body (BulkEditBody): One editorial decision for many targets.

            Every edit is optional and defaults to saying nothing, the same rule
            :class:`MonitoringBody` follows. ``profile`` distinguishes its two absences:
            omitting the field leaves every assignment alone, while sending it as null
            clears the assignments so those targets inherit the default profile again.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        BulkEditResponse | HTTPValidationError | Problem | Problem | str
    """

    return sync_detailed(
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    body: BulkEditBody,
) -> Response[BulkEditResponse | HTTPValidationError | Problem | Problem | str]:
    """Bulk Edit Targets

     Apply one monitoring value, profile assignment or numbering across a selection.

    Answered with every target's own outcome rather than a status code for
    the batch: a client that asked for forty edits needs to know which of
    them happened, and "207 partial" is not a fact it can render.

    Args:
        body (BulkEditBody): One editorial decision for many targets.

            Every edit is optional and defaults to saying nothing, the same rule
            :class:`MonitoringBody` follows. ``profile`` distinguishes its two absences:
            omitting the field leaves every assignment alone, while sending it as null
            clears the assignments so those targets inherit the default profile again.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[BulkEditResponse | HTTPValidationError | Problem | Problem | str]
    """

    kwargs = _get_kwargs(
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    body: BulkEditBody,
) -> BulkEditResponse | HTTPValidationError | Problem | Problem | str | None:
    """Bulk Edit Targets

     Apply one monitoring value, profile assignment or numbering across a selection.

    Answered with every target's own outcome rather than a status code for
    the batch: a client that asked for forty edits needs to know which of
    them happened, and "207 partial" is not a fact it can render.

    Args:
        body (BulkEditBody): One editorial decision for many targets.

            Every edit is optional and defaults to saying nothing, the same rule
            :class:`MonitoringBody` follows. ``profile`` distinguishes its two absences:
            omitting the field leaves every assignment alone, while sending it as null
            clears the assignments so those targets inherit the default profile again.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        BulkEditResponse | HTTPValidationError | Problem | Problem | str
    """

    return (
        await asyncio_detailed(
            client=client,
            body=body,
        )
    ).parsed
