from typing import Literal

RequestableTitleResponseCoverAspect = Literal["poster", "square"]

REQUESTABLE_TITLE_RESPONSE_COVER_ASPECT_VALUES: set[
    RequestableTitleResponseCoverAspect
] = {
    "poster",
    "square",
}


def check_requestable_title_response_cover_aspect(
    value: str,
) -> RequestableTitleResponseCoverAspect:
    if value in REQUESTABLE_TITLE_RESPONSE_COVER_ASPECT_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {REQUESTABLE_TITLE_RESPONSE_COVER_ASPECT_VALUES!r}"
    )
