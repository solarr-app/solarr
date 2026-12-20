from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...models.series_scene_numbers_body import SeriesSceneNumbersBody
from ...models.series_scene_numbers_response import SeriesSceneNumbersResponse
from ...types import UNSET, Response


def _get_kwargs(
    key: str,
    *,
    body: SeriesSceneNumbersBody,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "put",
        "url": "/api/v1/series/{key}/scene-numbers".format(
            key=quote(str(key), safe=""),
        ),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | Problem | SeriesSceneNumbersResponse | str | None:
    if response.status_code == 200:
        response_200 = SeriesSceneNumbersResponse.from_dict(response.json())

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
    HTTPValidationError | Problem | Problem | SeriesSceneNumbersResponse | str
]:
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
    body: SeriesSceneNumbersBody,
) -> Response[
    HTTPValidationError | Problem | Problem | SeriesSceneNumbersResponse | str
]:
    """Update Series Scene Numbers

     Replace how release names number a series' episodes.

    A release or incoming file is matched by an episode's scene numbers
    before its TVDB numbers, as upstream matches a scene source: a scene
    ``S02E01`` entered for TVDB ``S01E14`` makes ``Show.S02E01`` that
    episode. Manual entries stay across metadata refreshes while unchanged
    TheXEM rows remain refreshable (ADR-0080). The TV module validates
    it: an unknown or repeated episode, a season without a number, an
    entry with neither, or a negative number is refused with nothing
    stored.

    Args:
        key (str):
        body (SeriesSceneNumbersBody): Every episode's scene numbering; the list replaces the held
            one.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | SeriesSceneNumbersResponse | str]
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
    body: SeriesSceneNumbersBody,
) -> HTTPValidationError | Problem | Problem | SeriesSceneNumbersResponse | str | None:
    """Update Series Scene Numbers

     Replace how release names number a series' episodes.

    A release or incoming file is matched by an episode's scene numbers
    before its TVDB numbers, as upstream matches a scene source: a scene
    ``S02E01`` entered for TVDB ``S01E14`` makes ``Show.S02E01`` that
    episode. Manual entries stay across metadata refreshes while unchanged
    TheXEM rows remain refreshable (ADR-0080). The TV module validates
    it: an unknown or repeated episode, a season without a number, an
    entry with neither, or a negative number is refused with nothing
    stored.

    Args:
        key (str):
        body (SeriesSceneNumbersBody): Every episode's scene numbering; the list replaces the held
            one.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | SeriesSceneNumbersResponse | str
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
    body: SeriesSceneNumbersBody,
) -> Response[
    HTTPValidationError | Problem | Problem | SeriesSceneNumbersResponse | str
]:
    """Update Series Scene Numbers

     Replace how release names number a series' episodes.

    A release or incoming file is matched by an episode's scene numbers
    before its TVDB numbers, as upstream matches a scene source: a scene
    ``S02E01`` entered for TVDB ``S01E14`` makes ``Show.S02E01`` that
    episode. Manual entries stay across metadata refreshes while unchanged
    TheXEM rows remain refreshable (ADR-0080). The TV module validates
    it: an unknown or repeated episode, a season without a number, an
    entry with neither, or a negative number is refused with nothing
    stored.

    Args:
        key (str):
        body (SeriesSceneNumbersBody): Every episode's scene numbering; the list replaces the held
            one.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem | Problem | SeriesSceneNumbersResponse | str]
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
    body: SeriesSceneNumbersBody,
) -> HTTPValidationError | Problem | Problem | SeriesSceneNumbersResponse | str | None:
    """Update Series Scene Numbers

     Replace how release names number a series' episodes.

    A release or incoming file is matched by an episode's scene numbers
    before its TVDB numbers, as upstream matches a scene source: a scene
    ``S02E01`` entered for TVDB ``S01E14`` makes ``Show.S02E01`` that
    episode. Manual entries stay across metadata refreshes while unchanged
    TheXEM rows remain refreshable (ADR-0080). The TV module validates
    it: an unknown or repeated episode, a season without a number, an
    entry with neither, or a negative number is refused with nothing
    stored.

    Args:
        key (str):
        body (SeriesSceneNumbersBody): Every episode's scene numbering; the list replaces the held
            one.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem | Problem | SeriesSceneNumbersResponse | str
    """

    return (
        await asyncio_detailed(
            key=key,
            client=client,
            body=body,
        )
    ).parsed
