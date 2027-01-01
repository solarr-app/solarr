from typing import Literal

RemainingRequestsResponseCoverAspect = Literal["poster", "square"]

REMAINING_REQUESTS_RESPONSE_COVER_ASPECT_VALUES: set[
    RemainingRequestsResponseCoverAspect
] = {
    "poster",
    "square",
}


def check_remaining_requests_response_cover_aspect(
    value: str,
) -> RemainingRequestsResponseCoverAspect:
    if value in REMAINING_REQUESTS_RESPONSE_COVER_ASPECT_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {REMAINING_REQUESTS_RESPONSE_COVER_ASPECT_VALUES!r}"
    )
