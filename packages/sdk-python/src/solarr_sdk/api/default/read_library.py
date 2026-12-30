from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.page_envelope_library_row_response import PageEnvelopeLibraryRowResponse
from ...models.problem import Problem
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    kind: None | str | Unset = UNSET,
    query: str | Unset = "",
    monitored: bool | None | Unset = UNSET,
    missing_only: bool | Unset = False,
    cutoff_unmet: bool | Unset = False,
    numbering_suggested: bool | Unset = False,
    tag_id: list[int] | None | Unset = UNSET,
    sort: str | Unset = "title",
    descending: bool | None | Unset = UNSET,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> dict[str, Any]:

    params: dict[str, Any] = {}

    json_kind: None | str | Unset
    if isinstance(kind, Unset):
        json_kind = UNSET
    else:
        json_kind = kind
    params["kind"] = json_kind

    params["query"] = query

    json_monitored: bool | None | Unset
    if isinstance(monitored, Unset):
        json_monitored = UNSET
    else:
        json_monitored = monitored
    params["monitored"] = json_monitored

    params["missing_only"] = missing_only

    params["cutoff_unmet"] = cutoff_unmet

    params["numbering_suggested"] = numbering_suggested

    json_tag_id: list[int] | None | Unset
    if isinstance(tag_id, Unset):
        json_tag_id = UNSET
    elif isinstance(tag_id, list):
        json_tag_id = tag_id

    else:
        json_tag_id = tag_id
    params["tag_id"] = json_tag_id

    params["sort"] = sort

    json_descending: bool | None | Unset
    if isinstance(descending, Unset):
        json_descending = UNSET
    else:
        json_descending = descending
    params["descending"] = json_descending

    params["page"] = page

    params["page_size"] = page_size

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/library",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | PageEnvelopeLibraryRowResponse | Problem | None:
    if response.status_code == 200:
        response_200 = PageEnvelopeLibraryRowResponse.from_dict(response.json())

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
) -> Response[HTTPValidationError | Problem | PageEnvelopeLibraryRowResponse | Problem]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    kind: None | str | Unset = UNSET,
    query: str | Unset = "",
    monitored: bool | None | Unset = UNSET,
    missing_only: bool | Unset = False,
    cutoff_unmet: bool | Unset = False,
    numbering_suggested: bool | Unset = False,
    tag_id: list[int] | None | Unset = UNSET,
    sort: str | Unset = "title",
    descending: bool | None | Unset = UNSET,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> Response[HTTPValidationError | Problem | PageEnvelopeLibraryRowResponse | Problem]:
    """Read Library

     Every media type's targets in one paged, filtered, sorted list.

    ``missing_only`` selects targets with monitored items that have no file,
    before sorting and paging. ``cutoff_unmet`` selects monitored targets
    with a monitored, existing file below its effective profile cutoff.
    ``numbering_suggested`` selects targets whose metadata suggests another
    numbering than they have, which no write applies unasked.
    ``sort`` is any sortable field of ``GET /api/v1/library/fields``; the
    whole library is ordered before paging, unknown values last in either
    direction. Without ``descending`` the field's first direction applies
    (``descending_first``), so ``sort=missing`` alone lists the most
    missing first. Any other ``sort`` is refused (422).

    Args:
        kind (None | str | Unset):
        query (str | Unset):  Default: ''.
        monitored (bool | None | Unset):
        missing_only (bool | Unset):  Default: False.
        cutoff_unmet (bool | Unset):  Default: False.
        numbering_suggested (bool | Unset):  Default: False.
        tag_id (list[int] | None | Unset):
        sort (str | Unset):  Default: 'title'.
        descending (bool | None | Unset):
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | PageEnvelopeLibraryRowResponse | Problem]
    """

    kwargs = _get_kwargs(
        kind=kind,
        query=query,
        monitored=monitored,
        missing_only=missing_only,
        cutoff_unmet=cutoff_unmet,
        numbering_suggested=numbering_suggested,
        tag_id=tag_id,
        sort=sort,
        descending=descending,
        page=page,
        page_size=page_size,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient,
    kind: None | str | Unset = UNSET,
    query: str | Unset = "",
    monitored: bool | None | Unset = UNSET,
    missing_only: bool | Unset = False,
    cutoff_unmet: bool | Unset = False,
    numbering_suggested: bool | Unset = False,
    tag_id: list[int] | None | Unset = UNSET,
    sort: str | Unset = "title",
    descending: bool | None | Unset = UNSET,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> HTTPValidationError | Problem | PageEnvelopeLibraryRowResponse | Problem | None:
    """Read Library

     Every media type's targets in one paged, filtered, sorted list.

    ``missing_only`` selects targets with monitored items that have no file,
    before sorting and paging. ``cutoff_unmet`` selects monitored targets
    with a monitored, existing file below its effective profile cutoff.
    ``numbering_suggested`` selects targets whose metadata suggests another
    numbering than they have, which no write applies unasked.
    ``sort`` is any sortable field of ``GET /api/v1/library/fields``; the
    whole library is ordered before paging, unknown values last in either
    direction. Without ``descending`` the field's first direction applies
    (``descending_first``), so ``sort=missing`` alone lists the most
    missing first. Any other ``sort`` is refused (422).

    Args:
        kind (None | str | Unset):
        query (str | Unset):  Default: ''.
        monitored (bool | None | Unset):
        missing_only (bool | Unset):  Default: False.
        cutoff_unmet (bool | Unset):  Default: False.
        numbering_suggested (bool | Unset):  Default: False.
        tag_id (list[int] | None | Unset):
        sort (str | Unset):  Default: 'title'.
        descending (bool | None | Unset):
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | PageEnvelopeLibraryRowResponse | Problem
    """

    return sync_detailed(
        client=client,
        kind=kind,
        query=query,
        monitored=monitored,
        missing_only=missing_only,
        cutoff_unmet=cutoff_unmet,
        numbering_suggested=numbering_suggested,
        tag_id=tag_id,
        sort=sort,
        descending=descending,
        page=page,
        page_size=page_size,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    kind: None | str | Unset = UNSET,
    query: str | Unset = "",
    monitored: bool | None | Unset = UNSET,
    missing_only: bool | Unset = False,
    cutoff_unmet: bool | Unset = False,
    numbering_suggested: bool | Unset = False,
    tag_id: list[int] | None | Unset = UNSET,
    sort: str | Unset = "title",
    descending: bool | None | Unset = UNSET,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> Response[HTTPValidationError | Problem | PageEnvelopeLibraryRowResponse | Problem]:
    """Read Library

     Every media type's targets in one paged, filtered, sorted list.

    ``missing_only`` selects targets with monitored items that have no file,
    before sorting and paging. ``cutoff_unmet`` selects monitored targets
    with a monitored, existing file below its effective profile cutoff.
    ``numbering_suggested`` selects targets whose metadata suggests another
    numbering than they have, which no write applies unasked.
    ``sort`` is any sortable field of ``GET /api/v1/library/fields``; the
    whole library is ordered before paging, unknown values last in either
    direction. Without ``descending`` the field's first direction applies
    (``descending_first``), so ``sort=missing`` alone lists the most
    missing first. Any other ``sort`` is refused (422).

    Args:
        kind (None | str | Unset):
        query (str | Unset):  Default: ''.
        monitored (bool | None | Unset):
        missing_only (bool | Unset):  Default: False.
        cutoff_unmet (bool | Unset):  Default: False.
        numbering_suggested (bool | Unset):  Default: False.
        tag_id (list[int] | None | Unset):
        sort (str | Unset):  Default: 'title'.
        descending (bool | None | Unset):
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | PageEnvelopeLibraryRowResponse | Problem]
    """

    kwargs = _get_kwargs(
        kind=kind,
        query=query,
        monitored=monitored,
        missing_only=missing_only,
        cutoff_unmet=cutoff_unmet,
        numbering_suggested=numbering_suggested,
        tag_id=tag_id,
        sort=sort,
        descending=descending,
        page=page,
        page_size=page_size,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient,
    kind: None | str | Unset = UNSET,
    query: str | Unset = "",
    monitored: bool | None | Unset = UNSET,
    missing_only: bool | Unset = False,
    cutoff_unmet: bool | Unset = False,
    numbering_suggested: bool | Unset = False,
    tag_id: list[int] | None | Unset = UNSET,
    sort: str | Unset = "title",
    descending: bool | None | Unset = UNSET,
    page: int | Unset = 1,
    page_size: int | Unset = 50,
) -> HTTPValidationError | Problem | PageEnvelopeLibraryRowResponse | Problem | None:
    """Read Library

     Every media type's targets in one paged, filtered, sorted list.

    ``missing_only`` selects targets with monitored items that have no file,
    before sorting and paging. ``cutoff_unmet`` selects monitored targets
    with a monitored, existing file below its effective profile cutoff.
    ``numbering_suggested`` selects targets whose metadata suggests another
    numbering than they have, which no write applies unasked.
    ``sort`` is any sortable field of ``GET /api/v1/library/fields``; the
    whole library is ordered before paging, unknown values last in either
    direction. Without ``descending`` the field's first direction applies
    (``descending_first``), so ``sort=missing`` alone lists the most
    missing first. Any other ``sort`` is refused (422).

    Args:
        kind (None | str | Unset):
        query (str | Unset):  Default: ''.
        monitored (bool | None | Unset):
        missing_only (bool | Unset):  Default: False.
        cutoff_unmet (bool | Unset):  Default: False.
        numbering_suggested (bool | Unset):  Default: False.
        tag_id (list[int] | None | Unset):
        sort (str | Unset):  Default: 'title'.
        descending (bool | None | Unset):
        page (int | Unset):  Default: 1.
        page_size (int | Unset):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | PageEnvelopeLibraryRowResponse | Problem
    """

    return (
        await asyncio_detailed(
            client=client,
            kind=kind,
            query=query,
            monitored=monitored,
            missing_only=missing_only,
            cutoff_unmet=cutoff_unmet,
            numbering_suggested=numbering_suggested,
            tag_id=tag_id,
            sort=sort,
            descending=descending,
            page=page,
            page_size=page_size,
        )
    ).parsed
