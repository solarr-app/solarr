from http import HTTPStatus
from typing import Any, cast
from urllib.parse import quote

import httpx2

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.http_validation_error import HTTPValidationError
from ...models.problem import Problem
from ...types import UNSET, Response


def _get_kwargs(
    owner: str,
    key: str,
) -> dict[str, Any]:

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/api/v1/library/{owner}/{key}/poster".format(
            owner=quote(str(owner), safe=""),
            key=quote(str(key), safe=""),
        ),
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> HTTPValidationError | Problem | None:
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
        response_422 = HTTPValidationError.from_dict(response.json())

        return response_422

    if response.status_code == 502:
        response_502 = Problem.from_dict(response.json())

        return response_502

    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx2.Response
) -> Response[HTTPValidationError | Problem]:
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
) -> Response[HTTPValidationError | Problem]:
    """Read Target Poster

     The cover art for one library target, from disk or from the provider.

    A poster in the target's own folder is answered first. That file is the
    only art anyone chose — the operator put it there, or whatever managed
    the library before this host did — so a provider's current artwork does
    not overrule it. It also means a host with no metadata credential, or
    none reachable, still shows the art the library already has.

    Otherwise the URL comes from the metadata document the add resolved and
    stored, so no provider is reached to decide *which* image this is; the
    image itself is fetched once and then served from disk.

    The provider's is cached immutably because that cache is addressed by
    the source URL: a target whose provider re-arts it answers with a
    different image under a different ``ETag``, so there is no stale entry
    to expire. A local file is revalidated instead, because nothing stops
    the operator from replacing it in place.

    Args:
        owner (str):
        key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem]
    """

    kwargs = _get_kwargs(
        owner=owner,
        key=key,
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
) -> HTTPValidationError | Problem | None:
    """Read Target Poster

     The cover art for one library target, from disk or from the provider.

    A poster in the target's own folder is answered first. That file is the
    only art anyone chose — the operator put it there, or whatever managed
    the library before this host did — so a provider's current artwork does
    not overrule it. It also means a host with no metadata credential, or
    none reachable, still shows the art the library already has.

    Otherwise the URL comes from the metadata document the add resolved and
    stored, so no provider is reached to decide *which* image this is; the
    image itself is fetched once and then served from disk.

    The provider's is cached immutably because that cache is addressed by
    the source URL: a target whose provider re-arts it answers with a
    different image under a different ``ETag``, so there is no stale entry
    to expire. A local file is revalidated instead, because nothing stops
    the operator from replacing it in place.

    Args:
        owner (str):
        key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem
    """

    return sync_detailed(
        owner=owner,
        key=key,
        client=client,
    ).parsed


async def asyncio_detailed(
    owner: str,
    key: str,
    *,
    client: AuthenticatedClient,
) -> Response[HTTPValidationError | Problem]:
    """Read Target Poster

     The cover art for one library target, from disk or from the provider.

    A poster in the target's own folder is answered first. That file is the
    only art anyone chose — the operator put it there, or whatever managed
    the library before this host did — so a provider's current artwork does
    not overrule it. It also means a host with no metadata credential, or
    none reachable, still shows the art the library already has.

    Otherwise the URL comes from the metadata document the add resolved and
    stored, so no provider is reached to decide *which* image this is; the
    image itself is fetched once and then served from disk.

    The provider's is cached immutably because that cache is addressed by
    the source URL: a target whose provider re-arts it answers with a
    different image under a different ``ETag``, so there is no stale entry
    to expire. A local file is revalidated instead, because nothing stops
    the operator from replacing it in place.

    Args:
        owner (str):
        key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | Problem]
    """

    kwargs = _get_kwargs(
        owner=owner,
        key=key,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    owner: str,
    key: str,
    *,
    client: AuthenticatedClient,
) -> HTTPValidationError | Problem | None:
    """Read Target Poster

     The cover art for one library target, from disk or from the provider.

    A poster in the target's own folder is answered first. That file is the
    only art anyone chose — the operator put it there, or whatever managed
    the library before this host did — so a provider's current artwork does
    not overrule it. It also means a host with no metadata credential, or
    none reachable, still shows the art the library already has.

    Otherwise the URL comes from the metadata document the add resolved and
    stored, so no provider is reached to decide *which* image this is; the
    image itself is fetched once and then served from disk.

    The provider's is cached immutably because that cache is addressed by
    the source URL: a target whose provider re-arts it answers with a
    different image under a different ``ETag``, so there is no stale entry
    to expire. A local file is revalidated instead, because nothing stops
    the operator from replacing it in place.

    Args:
        owner (str):
        key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx2.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | Problem
    """

    return (
        await asyncio_detailed(
            owner=owner,
            key=key,
            client=client,
        )
    ).parsed
