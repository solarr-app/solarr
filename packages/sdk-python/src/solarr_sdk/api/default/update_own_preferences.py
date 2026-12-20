from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.interface_preferences_patch import InterfacePreferencesPatch
from ...models.interface_preferences_response import InterfacePreferencesResponse
from ...models.problem import Problem
from ...types import UNSET, Response


def _get_kwargs(
    *,
    body: InterfacePreferencesPatch,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "patch",
        "url": "/api/v1/session/preferences",
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> (
    HTTPValidationError | Problem | InterfacePreferencesResponse | Problem | str | None
):
    if response.status_code == 200:
        response_200 = InterfacePreferencesResponse.from_dict(response.json())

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
) -> Response[
    HTTPValidationError | Problem | InterfacePreferencesResponse | Problem | str
]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    body: InterfacePreferencesPatch,
) -> Response[
    HTTPValidationError | Problem | InterfacePreferencesResponse | Problem | str
]:
    """Update Own Preferences

     Merge a JSON merge patch into the signed-in account's preferences.

    The answer is the whole saved document.

    Args:
        body (InterfacePreferencesPatch): A JSON merge patch (RFC 7386) of the document
            (ADR-0062).

            An omitted key keeps its saved value; ``null`` clears it back to the
            default. Unknown keys are refused, and the merged document is validated
            as a whole before anything is saved.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | InterfacePreferencesResponse | Problem | str]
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
    body: InterfacePreferencesPatch,
) -> (
    HTTPValidationError | Problem | InterfacePreferencesResponse | Problem | str | None
):
    """Update Own Preferences

     Merge a JSON merge patch into the signed-in account's preferences.

    The answer is the whole saved document.

    Args:
        body (InterfacePreferencesPatch): A JSON merge patch (RFC 7386) of the document
            (ADR-0062).

            An omitted key keeps its saved value; ``null`` clears it back to the
            default. Unknown keys are refused, and the merged document is validated
            as a whole before anything is saved.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | InterfacePreferencesResponse | Problem | str
    """

    return sync_detailed(
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    body: InterfacePreferencesPatch,
) -> Response[
    HTTPValidationError | Problem | InterfacePreferencesResponse | Problem | str
]:
    """Update Own Preferences

     Merge a JSON merge patch into the signed-in account's preferences.

    The answer is the whole saved document.

    Args:
        body (InterfacePreferencesPatch): A JSON merge patch (RFC 7386) of the document
            (ADR-0062).

            An omitted key keeps its saved value; ``null`` clears it back to the
            default. Unknown keys are refused, and the merged document is validated
            as a whole before anything is saved.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | InterfacePreferencesResponse | Problem | str]
    """

    kwargs = _get_kwargs(
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    body: InterfacePreferencesPatch,
) -> (
    HTTPValidationError | Problem | InterfacePreferencesResponse | Problem | str | None
):
    """Update Own Preferences

     Merge a JSON merge patch into the signed-in account's preferences.

    The answer is the whole saved document.

    Args:
        body (InterfacePreferencesPatch): A JSON merge patch (RFC 7386) of the document
            (ADR-0062).

            An omitted key keeps its saved value; ``null`` clears it back to the
            default. Unknown keys are refused, and the merged document is validated
            as a whole before anything is saved.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | InterfacePreferencesResponse | Problem | str
    """

    return (
        await asyncio_detailed(
            client=client,
            body=body,
        )
    ).parsed
