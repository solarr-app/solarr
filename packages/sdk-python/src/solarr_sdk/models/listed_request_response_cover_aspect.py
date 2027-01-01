from typing import Literal

ListedRequestResponseCoverAspect = Literal["poster", "square"]

LISTED_REQUEST_RESPONSE_COVER_ASPECT_VALUES: set[ListedRequestResponseCoverAspect] = {
    "poster",
    "square",
}


def check_listed_request_response_cover_aspect(
    value: str,
) -> ListedRequestResponseCoverAspect:
    if value in LISTED_REQUEST_RESPONSE_COVER_ASPECT_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {LISTED_REQUEST_RESPONSE_COVER_ASPECT_VALUES!r}"
    )
