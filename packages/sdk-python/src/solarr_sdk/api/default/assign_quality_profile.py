from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...models.profile_assignment_body import ProfileAssignmentBody
from ...models.quality_assignment_response import QualityAssignmentResponse
from ...types import UNSET, Response


def _get_kwargs(
    *,
    body: ProfileAssignmentBody,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "put",
        "url": "/api/v1/quality-profile-assignments",
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | Problem | QualityAssignmentResponse | str | None:
    if response.status_code == 200:
        response_200 = QualityAssignmentResponse.from_dict(response.json())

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
) -> Response[
    HTTPValidationError | Problem | Problem | QualityAssignmentResponse | str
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
    body: ProfileAssignmentBody,
) -> Response[
    HTTPValidationError | Problem | Problem | QualityAssignmentResponse | str
]:
    """Assign Profile

     Assign one target's quality profile, or clear it back to the default.

    The answer states both halves: ``assigned`` is what this target was
    told to use and ``effective`` is what it will actually select releases
    with, so a caller that just cleared an assignment can see the default
    it inherited rather than having to ask again.

    Args:
        body (ProfileAssignmentBody): The profile one target selects releases with, or no profile
            at all.

            ``profile`` is nullable for the same reason it is on
            :class:`BulkEditBody`, and clearing it means the same thing here: a null
            drops the target's own assignment so it inherits the default profile
            again, which is a real editorial decision and not a way of saying nothing.
            A deployment that redefines the default is the whole point of inheriting
            it, so returning a target to the default has to be sayable.

            The field is required, though, where the bulk body's is optional. A bulk
            edit carries two independent edits and has to distinguish leaving the
            assignment alone from clearing it; this body edits one thing, so a request
            that omits it is not an edit at all and is refused rather than answered
            with a no-op that reads like success.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | QualityAssignmentResponse | str]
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
    body: ProfileAssignmentBody,
) -> HTTPValidationError | Problem | Problem | QualityAssignmentResponse | str | None:
    """Assign Profile

     Assign one target's quality profile, or clear it back to the default.

    The answer states both halves: ``assigned`` is what this target was
    told to use and ``effective`` is what it will actually select releases
    with, so a caller that just cleared an assignment can see the default
    it inherited rather than having to ask again.

    Args:
        body (ProfileAssignmentBody): The profile one target selects releases with, or no profile
            at all.

            ``profile`` is nullable for the same reason it is on
            :class:`BulkEditBody`, and clearing it means the same thing here: a null
            drops the target's own assignment so it inherits the default profile
            again, which is a real editorial decision and not a way of saying nothing.
            A deployment that redefines the default is the whole point of inheriting
            it, so returning a target to the default has to be sayable.

            The field is required, though, where the bulk body's is optional. A bulk
            edit carries two independent edits and has to distinguish leaving the
            assignment alone from clearing it; this body edits one thing, so a request
            that omits it is not an edit at all and is refused rather than answered
            with a no-op that reads like success.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | QualityAssignmentResponse | str
    """

    return sync_detailed(
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    body: ProfileAssignmentBody,
) -> Response[
    HTTPValidationError | Problem | Problem | QualityAssignmentResponse | str
]:
    """Assign Profile

     Assign one target's quality profile, or clear it back to the default.

    The answer states both halves: ``assigned`` is what this target was
    told to use and ``effective`` is what it will actually select releases
    with, so a caller that just cleared an assignment can see the default
    it inherited rather than having to ask again.

    Args:
        body (ProfileAssignmentBody): The profile one target selects releases with, or no profile
            at all.

            ``profile`` is nullable for the same reason it is on
            :class:`BulkEditBody`, and clearing it means the same thing here: a null
            drops the target's own assignment so it inherits the default profile
            again, which is a real editorial decision and not a way of saying nothing.
            A deployment that redefines the default is the whole point of inheriting
            it, so returning a target to the default has to be sayable.

            The field is required, though, where the bulk body's is optional. A bulk
            edit carries two independent edits and has to distinguish leaving the
            assignment alone from clearing it; this body edits one thing, so a request
            that omits it is not an edit at all and is refused rather than answered
            with a no-op that reads like success.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | QualityAssignmentResponse | str]
    """

    kwargs = _get_kwargs(
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    body: ProfileAssignmentBody,
) -> HTTPValidationError | Problem | Problem | QualityAssignmentResponse | str | None:
    """Assign Profile

     Assign one target's quality profile, or clear it back to the default.

    The answer states both halves: ``assigned`` is what this target was
    told to use and ``effective`` is what it will actually select releases
    with, so a caller that just cleared an assignment can see the default
    it inherited rather than having to ask again.

    Args:
        body (ProfileAssignmentBody): The profile one target selects releases with, or no profile
            at all.

            ``profile`` is nullable for the same reason it is on
            :class:`BulkEditBody`, and clearing it means the same thing here: a null
            drops the target's own assignment so it inherits the default profile
            again, which is a real editorial decision and not a way of saying nothing.
            A deployment that redefines the default is the whole point of inheriting
            it, so returning a target to the default has to be sayable.

            The field is required, though, where the bulk body's is optional. A bulk
            edit carries two independent edits and has to distinguish leaving the
            assignment alone from clearing it; this body edits one thing, so a request
            that omits it is not an edit at all and is refused rather than answered
            with a no-op that reads like success.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | QualityAssignmentResponse | str
    """

    return (
        await asyncio_detailed(
            client=client,
            body=body,
        )
    ).parsed
