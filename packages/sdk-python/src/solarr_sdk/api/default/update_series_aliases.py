from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...models.series_aliases_body import SeriesAliasesBody
from ...models.series_aliases_response import SeriesAliasesResponse
from ...types import UNSET, Response


def _get_kwargs(
    key: str,
    *,
    body: SeriesAliasesBody,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "put",
        "url": "/api/v1/series/{key}/aliases".format(
            key=quote(str(key), safe=""),
        ),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | Problem | SeriesAliasesResponse | str | None:
    if response.status_code == 200:
        response_200 = SeriesAliasesResponse.from_dict(response.json())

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
) -> Response[HTTPValidationError | Problem | Problem | SeriesAliasesResponse | str]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    key: str,
    *,
    client: AuthenticatedClient,
    body: SeriesAliasesBody,
) -> Response[HTTPValidationError | Problem | Problem | SeriesAliasesResponse | str]:
    """Update Series Aliases

     Replace a series' alternative titles, each optionally tied to a season.

    A season-scoped title is how a release naming one season by its own
    title (anime's ``Title Second Arc - 05``) reaches that season. One whose
    releases number that season as another states it as ``scene_season``:
    ``Title Curse S01E05`` is S02E05 with season 2 and scene season 1. A
    title that stands for several seasons is listed once for each, and a
    release is read by the entry with the highest release season at or below
    its own. The TV module validates the list as it validates any series
    write: a blank title, a title repeated without a season or with the same
    release season, one that binds like the series' own
    title, a negative season, or a scene season without the season it stands
    for is refused with nothing stored.

    Args:
        key (str):
        body (SeriesAliasesBody): Every alternative title a series goes by; the list replaces the
            held one.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | SeriesAliasesResponse | str]
    """

    kwargs = _get_kwargs(
        key=key,
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    key: str,
    *,
    client: AuthenticatedClient,
    body: SeriesAliasesBody,
) -> HTTPValidationError | Problem | Problem | SeriesAliasesResponse | str | None:
    """Update Series Aliases

     Replace a series' alternative titles, each optionally tied to a season.

    A season-scoped title is how a release naming one season by its own
    title (anime's ``Title Second Arc - 05``) reaches that season. One whose
    releases number that season as another states it as ``scene_season``:
    ``Title Curse S01E05`` is S02E05 with season 2 and scene season 1. A
    title that stands for several seasons is listed once for each, and a
    release is read by the entry with the highest release season at or below
    its own. The TV module validates the list as it validates any series
    write: a blank title, a title repeated without a season or with the same
    release season, one that binds like the series' own
    title, a negative season, or a scene season without the season it stands
    for is refused with nothing stored.

    Args:
        key (str):
        body (SeriesAliasesBody): Every alternative title a series goes by; the list replaces the
            held one.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | SeriesAliasesResponse | str
    """

    return sync_detailed(
        key=key,
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    key: str,
    *,
    client: AuthenticatedClient,
    body: SeriesAliasesBody,
) -> Response[HTTPValidationError | Problem | Problem | SeriesAliasesResponse | str]:
    """Update Series Aliases

     Replace a series' alternative titles, each optionally tied to a season.

    A season-scoped title is how a release naming one season by its own
    title (anime's ``Title Second Arc - 05``) reaches that season. One whose
    releases number that season as another states it as ``scene_season``:
    ``Title Curse S01E05`` is S02E05 with season 2 and scene season 1. A
    title that stands for several seasons is listed once for each, and a
    release is read by the entry with the highest release season at or below
    its own. The TV module validates the list as it validates any series
    write: a blank title, a title repeated without a season or with the same
    release season, one that binds like the series' own
    title, a negative season, or a scene season without the season it stands
    for is refused with nothing stored.

    Args:
        key (str):
        body (SeriesAliasesBody): Every alternative title a series goes by; the list replaces the
            held one.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | SeriesAliasesResponse | str]
    """

    kwargs = _get_kwargs(
        key=key,
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    key: str,
    *,
    client: AuthenticatedClient,
    body: SeriesAliasesBody,
) -> HTTPValidationError | Problem | Problem | SeriesAliasesResponse | str | None:
    """Update Series Aliases

     Replace a series' alternative titles, each optionally tied to a season.

    A season-scoped title is how a release naming one season by its own
    title (anime's ``Title Second Arc - 05``) reaches that season. One whose
    releases number that season as another states it as ``scene_season``:
    ``Title Curse S01E05`` is S02E05 with season 2 and scene season 1. A
    title that stands for several seasons is listed once for each, and a
    release is read by the entry with the highest release season at or below
    its own. The TV module validates the list as it validates any series
    write: a blank title, a title repeated without a season or with the same
    release season, one that binds like the series' own
    title, a negative season, or a scene season without the season it stands
    for is refused with nothing stored.

    Args:
        key (str):
        body (SeriesAliasesBody): Every alternative title a series goes by; the list replaces the
            held one.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | SeriesAliasesResponse | str
    """

    return (
        await asyncio_detailed(
            key=key,
            client=client,
            body=body,
        )
    ).parsed
