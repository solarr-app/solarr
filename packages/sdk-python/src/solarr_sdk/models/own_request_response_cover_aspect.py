from typing import Literal

OwnRequestResponseCoverAspect = Literal["poster", "square"]

OWN_REQUEST_RESPONSE_COVER_ASPECT_VALUES: set[OwnRequestResponseCoverAspect] = {
    "poster",
    "square",
}


def check_own_request_response_cover_aspect(
    value: str,
) -> OwnRequestResponseCoverAspect:
    if value in OWN_REQUEST_RESPONSE_COVER_ASPECT_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {OWN_REQUEST_RESPONSE_COVER_ASPECT_VALUES!r}"
    )
