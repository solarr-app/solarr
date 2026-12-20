from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.custom_format_import_response import CustomFormatImportResponse
from ...models.format_import_body import FormatImportBody
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...types import UNSET, Response


def _get_kwargs(
    *,
    body: FormatImportBody,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/api/v1/custom-formats/import",
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> CustomFormatImportResponse | HTTPValidationError | Problem | Problem | str | None:
    if response.status_code == 200:
        response_200 = CustomFormatImportResponse.from_dict(response.json())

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
    CustomFormatImportResponse | HTTPValidationError | Problem | Problem | str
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
    body: FormatImportBody,
) -> Response[
    CustomFormatImportResponse | HTTPValidationError | Problem | Problem | str
]:
    """Import Formats

     Translate upstream format documents, storing what can be stored.

    The same translation ``translateCustomFormats`` answers with, followed
    by the write, so the preview and the store cannot disagree about what a
    document means. Offered for a script or a CLI, which has nobody to show
    a preview to; a client with a person in front of it should translate
    first and write through the per-format routes.

    Answered with a report rather than a status code for the batch. One
    unexpressible condition in a forty-format guide must not refuse the
    other thirty-nine (ADR-0022 Decision 1), so a caller is told what was
    stored, what was refused, and every condition that did not survive.

    Args:
        body (FormatImportBody): Upstream custom-format documents to translate into stored
            formats.

            ``surface`` is required and never guessed. The two applications number
            their sources differently, so the same document read against the wrong one
            yields a format that tests the wrong thing — a failure nothing downstream
            can detect, which is exactly the kind this host refuses to risk on a
            default.

            ``documents`` is declared as open objects on purpose. What they carry is
            upstream's own resource shape, key for key, and naming those keys in this
            module would move upstream's vocabulary into core. The translation and the
            keys both live behind the compatibility boundary; what comes back is a
            typed native report.

            ``replace`` decides what an existing key means. Left alone, a document
            whose name is already stored is refused and said so, because overwriting a
            format someone has since edited by hand is not what "import a guide"
            usually means. Set, it overwrites deliberately.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[CustomFormatImportResponse | HTTPValidationError | Problem | Problem | str]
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
    body: FormatImportBody,
) -> CustomFormatImportResponse | HTTPValidationError | Problem | Problem | str | None:
    """Import Formats

     Translate upstream format documents, storing what can be stored.

    The same translation ``translateCustomFormats`` answers with, followed
    by the write, so the preview and the store cannot disagree about what a
    document means. Offered for a script or a CLI, which has nobody to show
    a preview to; a client with a person in front of it should translate
    first and write through the per-format routes.

    Answered with a report rather than a status code for the batch. One
    unexpressible condition in a forty-format guide must not refuse the
    other thirty-nine (ADR-0022 Decision 1), so a caller is told what was
    stored, what was refused, and every condition that did not survive.

    Args:
        body (FormatImportBody): Upstream custom-format documents to translate into stored
            formats.

            ``surface`` is required and never guessed. The two applications number
            their sources differently, so the same document read against the wrong one
            yields a format that tests the wrong thing — a failure nothing downstream
            can detect, which is exactly the kind this host refuses to risk on a
            default.

            ``documents`` is declared as open objects on purpose. What they carry is
            upstream's own resource shape, key for key, and naming those keys in this
            module would move upstream's vocabulary into core. The translation and the
            keys both live behind the compatibility boundary; what comes back is a
            typed native report.

            ``replace`` decides what an existing key means. Left alone, a document
            whose name is already stored is refused and said so, because overwriting a
            format someone has since edited by hand is not what "import a guide"
            usually means. Set, it overwrites deliberately.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        CustomFormatImportResponse | HTTPValidationError | Problem | Problem | str
    """

    return sync_detailed(
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    body: FormatImportBody,
) -> Response[
    CustomFormatImportResponse | HTTPValidationError | Problem | Problem | str
]:
    """Import Formats

     Translate upstream format documents, storing what can be stored.

    The same translation ``translateCustomFormats`` answers with, followed
    by the write, so the preview and the store cannot disagree about what a
    document means. Offered for a script or a CLI, which has nobody to show
    a preview to; a client with a person in front of it should translate
    first and write through the per-format routes.

    Answered with a report rather than a status code for the batch. One
    unexpressible condition in a forty-format guide must not refuse the
    other thirty-nine (ADR-0022 Decision 1), so a caller is told what was
    stored, what was refused, and every condition that did not survive.

    Args:
        body (FormatImportBody): Upstream custom-format documents to translate into stored
            formats.

            ``surface`` is required and never guessed. The two applications number
            their sources differently, so the same document read against the wrong one
            yields a format that tests the wrong thing — a failure nothing downstream
            can detect, which is exactly the kind this host refuses to risk on a
            default.

            ``documents`` is declared as open objects on purpose. What they carry is
            upstream's own resource shape, key for key, and naming those keys in this
            module would move upstream's vocabulary into core. The translation and the
            keys both live behind the compatibility boundary; what comes back is a
            typed native report.

            ``replace`` decides what an existing key means. Left alone, a document
            whose name is already stored is refused and said so, because overwriting a
            format someone has since edited by hand is not what "import a guide"
            usually means. Set, it overwrites deliberately.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[CustomFormatImportResponse | HTTPValidationError | Problem | Problem | str]
    """

    kwargs = _get_kwargs(
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    body: FormatImportBody,
) -> CustomFormatImportResponse | HTTPValidationError | Problem | Problem | str | None:
    """Import Formats

     Translate upstream format documents, storing what can be stored.

    The same translation ``translateCustomFormats`` answers with, followed
    by the write, so the preview and the store cannot disagree about what a
    document means. Offered for a script or a CLI, which has nobody to show
    a preview to; a client with a person in front of it should translate
    first and write through the per-format routes.

    Answered with a report rather than a status code for the batch. One
    unexpressible condition in a forty-format guide must not refuse the
    other thirty-nine (ADR-0022 Decision 1), so a caller is told what was
    stored, what was refused, and every condition that did not survive.

    Args:
        body (FormatImportBody): Upstream custom-format documents to translate into stored
            formats.

            ``surface`` is required and never guessed. The two applications number
            their sources differently, so the same document read against the wrong one
            yields a format that tests the wrong thing — a failure nothing downstream
            can detect, which is exactly the kind this host refuses to risk on a
            default.

            ``documents`` is declared as open objects on purpose. What they carry is
            upstream's own resource shape, key for key, and naming those keys in this
            module would move upstream's vocabulary into core. The translation and the
            keys both live behind the compatibility boundary; what comes back is a
            typed native report.

            ``replace`` decides what an existing key means. Left alone, a document
            whose name is already stored is refused and said so, because overwriting a
            format someone has since edited by hand is not what "import a guide"
            usually means. Set, it overwrites deliberately.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        CustomFormatImportResponse | HTTPValidationError | Problem | Problem | str
    """

    return (
        await asyncio_detailed(
            client=client,
            body=body,
        )
    ).parsed
