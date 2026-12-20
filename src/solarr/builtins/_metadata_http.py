"""Small JSON/HTTP helpers for built-in metadata providers."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import cast
from urllib.error import HTTPError
from urllib.request import Request

from ._http import credential_urlopen, deadline_urlopen, read_capped

JsonObject = dict[str, object]

#: Well past the longest series' episode list.
_MAX_RESPONSE_BYTES = 32 * 1024 * 1024


class MetadataNotFound(Exception):
    pass


def json_request(request: Request, *, timeout: float, credentialed: bool = False) -> JsonObject:
    try:
        response = (
            credential_urlopen(request, timeout=timeout)
            if credentialed
            else deadline_urlopen(request, timeout=timeout)
        )
        with response:
            value: object = json.loads(
                read_capped(response, limit=_MAX_RESPONSE_BYTES, source="metadata")
            )
    except HTTPError as error:
        if error.code == 404:
            raise MetadataNotFound from None
        raise
    if not isinstance(value, dict):
        raise TypeError("metadata response must be a JSON object")
    return cast(JsonObject, value)


def object_value(value: object) -> JsonObject | None:
    return cast(JsonObject, value) if isinstance(value, dict) else None


def objects_value(value: object) -> tuple[JsonObject, ...]:
    if not isinstance(value, list):
        return ()
    values = cast(list[object], value)
    return tuple(cast(JsonObject, item) for item in values if isinstance(item, dict))


def text_value(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def integer_value(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def float_value(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def string_tuple(value: object, *, field: str = "name") -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    result: list[str] = []
    for item in cast(list[object], value):
        text = text_value(item)
        if not text and isinstance(item, Mapping):
            mapping = cast(Mapping[str, object], item)
            text = text_value(mapping.get(field))
        if text:
            result.append(text)
    return tuple(result)


def json_array_request(
    request: Request, *, timeout: float, credentialed: bool = False
) -> tuple[JsonObject, ...]:
    """Read a response whose top level is a JSON array of objects.

    Separate from :func:`json_request` because some providers answer a search
    with a bare array rather than wrapping it in an envelope, and the object
    reader rejects that shape rather than guessing at it.
    """

    try:
        response = (
            credential_urlopen(request, timeout=timeout)
            if credentialed
            else deadline_urlopen(request, timeout=timeout)
        )
        with response:
            value: object = json.loads(
                read_capped(response, limit=_MAX_RESPONSE_BYTES, source="metadata")
            )
    except HTTPError as error:
        if error.code == 404:
            raise MetadataNotFound from None
        raise
    if not isinstance(value, list):
        raise TypeError("metadata response must be a JSON array")
    return objects_value(cast(list[object], value))
